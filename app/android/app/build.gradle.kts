plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

abstract class BundleModel : DefaultTask() {
    @get:InputFile
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val model: RegularFileProperty

    @get:OutputDirectory
    abstract val outputDirectory: DirectoryProperty

    @TaskAction
    fun bundle() {
        val target = outputDirectory.file("neuro-shield.onnx").get().asFile
        target.parentFile.mkdirs()
        model.get().asFile.copyTo(target, overwrite = true)
    }
}

android {
    namespace = "org.neuroshield.neuro_shield"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "org.neuroshield.neuro_shield"
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }
}

val modelFile = rootProject.file(
    providers.gradleProperty("neuroShieldModel").getOrElse("../../neuro-shield.onnx")
)
androidComponents.onVariants { variant ->
    val variantName = variant.name.replaceFirstChar { it.uppercase() }
    val generate = tasks.register<BundleModel>("bundle${variantName}OnnxModel") {
        model.fileValue(modelFile)
    }
    variant.sources.assets?.addGeneratedSourceDirectory(generate, BundleModel::outputDirectory)
}

dependencies {
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.32.0")
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}
