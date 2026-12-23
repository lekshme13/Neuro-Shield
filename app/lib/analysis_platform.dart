import 'dart:typed_data' show Float64List;

import 'package:flutter/foundation.dart' show compute;
import 'package:flutter/services.dart';

import 'session_csv.dart';

const alertCutoff = 0.65;

abstract class AnalysisPlatform {
  const AnalysisPlatform();

  Future<Uint8List?> pickCsv();
  Future<Uint8List> loadDemo();
  Future<bool> saveReport(Uint8List bytes);
  Future<ScoredBatch> score(SessionBatch batch);
  Future<ScoredBatch> analyze(Uint8List bytes) async =>
      score(await compute(parseSessionCsv, bytes));
}

class ScoredBatch {
  const ScoredBatch(this.batch, this.results, this.modelSha256);

  final SessionBatch batch;
  final List<SessionResult> results;
  final String modelSha256;
}

class AndroidAnalysisPlatform extends AnalysisPlatform {
  const AndroidAnalysisPlatform();

  static const _channel = MethodChannel('org.neuroshield/analysis');

  @override
  Future<Uint8List?> pickCsv() => _channel.invokeMethod<Uint8List>('pickCsv');

  @override
  Future<Uint8List> loadDemo() async {
    final data = await rootBundle.load('assets/demo.csv');
    return data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes);
  }

  @override
  Future<bool> saveReport(Uint8List bytes) async =>
      await _channel.invokeMethod<bool>('saveReport', bytes) ?? false;

  @override
  Future<ScoredBatch> score(SessionBatch batch) async {
    final reply = await _channel.invokeMapMethod<String, Object>(
      'score',
      batch.columns,
    );
    final values = reply?['scores'];
    final hash = reply?['modelSha256'];
    if (values is! Float64List ||
        values.length != batch.length ||
        hash is! String ||
        !RegExp(r'^[0-9a-f]{64}$').hasMatch(hash)) {
      throw const FormatException('The model returned an incomplete result.');
    }
    return ScoredBatch(batch, reviewScores(values), hash);
  }
}

class SessionResult {
  const SessionResult({required this.record, required this.score});

  final int record;
  final double score;

  bool get flagged => score >= alertCutoff;
}

List<SessionResult> reviewScores(List<double> scores) {
  return List.generate(scores.length, (index) {
    final raw = scores[index];
    if (!raw.isFinite || raw < -1e-6 || raw > 1 + 1e-6) {
      throw const FormatException('The model returned an invalid score.');
    }
    final rounded = (raw.clamp(0, 1) * 10000).round() / 10000;
    return SessionResult(record: index + 1, score: rounded);
  });
}
