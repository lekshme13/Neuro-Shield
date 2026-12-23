import 'dart:convert';
import 'dart:typed_data';

import 'analysis_platform.dart';

// Only generated values go into the report. Never copy raw CSV cells.
Uint8List reviewReport(List<SessionResult> records, String modelSha256) {
  if (records.isEmpty || !RegExp(r'^[0-9a-f]{64}$').hasMatch(modelSha256)) {
    throw const FormatException('Cannot create this report.');
  }
  final csv = StringBuffer('record,score,flagged,cutoff,model_sha256\r\n');
  for (final item in records) {
    csv.write(
      '${item.record},${item.score.toStringAsFixed(4)},'
      '${item.flagged},$alertCutoff,$modelSha256\r\n',
    );
  }
  return utf8.encode(csv.toString());
}
