package org.neuroshield.neuro_shield

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.ContentResolver
import android.content.Intent
import android.net.Uri
import android.os.Trace
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.nio.DoubleBuffer
import java.security.MessageDigest
import java.util.concurrent.Executors

@Suppress("DEPRECATION")
class MainActivity : FlutterActivity() {
    private val worker = Executors.newSingleThreadExecutor()
    private val environment by lazy { OrtEnvironment.getEnvironment() }
    private var session: OrtSession? = null
    private lateinit var modelSha256: String
    private var channel: MethodChannel? = null
    private data class Picker(
        val request: Int,
        val reply: MethodChannel.Result,
        val report: ByteArray? = null,
    )
    private var pendingPicker: Picker? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "org.neuroshield/analysis")
        channel?.setMethodCallHandler { call, result ->
            when (call.method) {
                "pickCsv" -> pickCsv(result)
                "saveReport" -> saveReport(call.arguments as? ByteArray, result)
                "score" -> runInBackground(result, "model", "The model could not score this file.") {
                    val scores = score(call.arguments as? Map<*, *> ?: error("Missing model input"))
                    mapOf("scores" to scores, "modelSha256" to modelSha256)
                }
                else -> result.notImplemented()
            }
        }
    }

    private fun pickCsv(result: MethodChannel.Result) {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "*/*"
            putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("text/csv", "text/plain", "application/csv", "application/vnd.ms-excel"))
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        launchPicker(intent, Picker(PICK_CSV, result))
    }

    private fun saveReport(bytes: ByteArray?, result: MethodChannel.Result) {
        if (bytes == null || bytes.isEmpty() || bytes.size > MAX_CSV_BYTES) {
            result.error("report_size", "Invalid report size.", null)
            return
        }
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "text/csv"
            putExtra(Intent.EXTRA_TITLE, "neuro-shield-report.csv")
            addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        }
        launchPicker(intent, Picker(SAVE_REPORT, result, bytes))
    }

    private fun launchPicker(intent: Intent, picker: Picker) {
        if (pendingPicker != null) {
            picker.reply.error("picker_busy", "The file picker is already open.", null)
            return
        }
        try {
            pendingPicker = picker
            startActivityForResult(intent, picker.request)
        } catch (_: ActivityNotFoundException) {
            pendingPicker = null
            picker.reply.error("picker_unavailable", "Android could not open the file picker.", null)
        } catch (_: SecurityException) {
            pendingPicker = null
            picker.reply.error("picker_denied", "Android denied access to the file picker.", null)
        }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        val picker = pendingPicker ?: return
        if (requestCode != picker.request) return
        val reply = picker.reply
        pendingPicker = null
        if (resultCode != Activity.RESULT_OK) {
            reply.success(null)
            return
        }
        val uri = data?.data
        if (uri == null || uri.scheme != ContentResolver.SCHEME_CONTENT) {
            reply.error("csv_uri", "Android could not open this file.", null)
            return
        }
        val report = picker.report
        if (report != null) {
            runInBackground(reply, "csv_write", "Android could not save the report.") {
                val output = contentResolver.openOutputStream(uri, "wt")
                    ?: throw IOException("Destination unavailable")
                output.use { it.write(report) }
                true
            }
            return
        }
        runInBackground(reply, "csv_read", "Android could not read this file.") { readCsv(uri) }
    }

    private fun readCsv(uri: Uri): ByteArray {
        val input = contentResolver.openInputStream(uri) ?: throw IOException("File unavailable")
        return input.use { stream ->
            val buffer = ByteArray(8192)
            val content = ByteArrayOutputStream()
            while (true) {
                val count = stream.read(buffer)
                if (count == -1) break
                if (content.size() + count > MAX_CSV_BYTES) throw CsvTooLarge()
                content.write(buffer, 0, count)
            }
            content.toByteArray()
        }
    }

    private fun score(columns: Map<*, *>): DoubleArray {
        val rowCount = (columns[numericColumns.first()] as? DoubleArray)?.size ?: 0
        require(rowCount in 1..MAX_CSV_RECORDS)
        val shape = longArrayOf(rowCount.toLong(), 1L)
        val tensors = mutableMapOf<String, OnnxTensor>()
        try {
            for (name in numericColumns) {
                val values = columns[name] as? DoubleArray ?: error("Missing numeric input")
                require(values.size == rowCount && values.all { it.isFinite() })
                tensors[name] = OnnxTensor.createTensor(environment, DoubleBuffer.wrap(values), shape)
            }
            for (name in categoryColumns) {
                val values = columns[name] as? List<*> ?: error("Missing category input")
                require(values.size == rowCount)
                val text = Array(rowCount) { values[it] as? String ?: error("Invalid category input") }
                tensors[name] = OnnxTensor.createTensor(environment, text, shape)
            }
            val localSession = session ?: openModel().also { session = it }
            Trace.beginSection("NeuroShield.score")
            try {
                localSession.run(tensors).use { result ->
                    val probabilities = result.get("probabilities").orElse(null)?.value as? Array<*>
                        ?: error("Missing model scores")
                    require(probabilities.size == rowCount)
                    return DoubleArray(rowCount) { index ->
                        val row = probabilities[index] as? FloatArray ?: error("Invalid model score")
                        row[1].toDouble()
                    }
                }
            } finally {
                Trace.endSection()
            }
        } finally {
            tensors.values.forEach { it.close() }
        }
    }

    private fun openModel(): OrtSession {
        Trace.beginSection("NeuroShield.modelLoad")
        try {
            val asset = assets.open("neuro-shield.onnx").use { it.readBytes() }
            modelSha256 = MessageDigest.getInstance("SHA-256").digest(asset)
                .joinToString("") { "%02x".format(it) }
            return OrtSession.SessionOptions().use { options ->
                options.setIntraOpNumThreads(1)
                environment.createSession(asset, options)
            }
        } finally {
            Trace.endSection()
        }
    }

    private fun runInBackground(
        result: MethodChannel.Result,
        errorCode: String,
        errorMessage: String,
        action: () -> Any,
    ) {
        worker.execute {
            try {
                result.success(action())
            } catch (_: CsvTooLarge) {
                result.error("csv_size", "Choose a CSV file no larger than 2 MiB.", null)
            } catch (_: Exception) {
                result.error(errorCode, errorMessage, null)
            } catch (_: LinkageError) {
                result.error(errorCode, errorMessage, null)
            }
        }
    }

    override fun onDestroy() {
        channel?.setMethodCallHandler(null)
        pendingPicker?.reply?.success(null)
        pendingPicker = null
        worker.execute { session?.close() }
        worker.shutdown()
        super.onDestroy()
    }

    private class CsvTooLarge : IOException()

    companion object {
        private const val PICK_CSV = 601
        private const val SAVE_REPORT = 602
        private const val MAX_CSV_BYTES = 2 * 1024 * 1024
        private const val MAX_CSV_RECORDS = 5000
        private val numericColumns = listOf(
            "network_packet_size", "login_attempts", "session_duration",
            "ip_reputation_score", "failed_logins", "unusual_time_access",
        )
        private val categoryColumns = listOf("protocol_type", "encryption_used", "browser_type")
    }
}
