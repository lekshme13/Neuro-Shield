import 'dart:typed_data';

import 'analysis_platform.dart';
import 'session_csv.dart';

// Medians and modes from the 4,218 normal training records.
// See verify_explanations.py to reproduce these values and the demo checks.
const referenceValues = <String, Object>{
  'network_packet_size': 499.0,
  'login_attempts': 4.0,
  'session_duration': 555.5192800019131,
  'ip_reputation_score': 0.2930160188777984,
  'failed_logins': 1.0,
  'unusual_time_access': 0.0,
  'protocol_type': 'TCP',
  'encryption_used': 'AES',
  'browser_type': 'Chrome',
};

class Contribution {
  const Contribution(this.field, this.value, this.delta);
  final String field;
  final Object value;
  final double delta;
}

class Explanation {
  const Explanation(this.referenceScore, this.contributions);
  final double referenceScore;
  final List<Contribution> contributions;
}

// A set bit selects this record's value. Other fields use the reference.
// All 512 combinations go to ONNX in one batch, only on request.
Future<Explanation> explainRecord(
  AnalysisPlatform platform,
  ScoredBatch analysis,
  SessionResult item,
) async {
  final size = 1 << inputColumns.length;
  final row = item.record - 1;
  final columns = <String, Object>{};
  for (final (i, name) in inputColumns.indexed) {
    final source = analysis.batch.columns[name] as List;
    final value = source[row];
    final reference = referenceValues[name]!;
    if (reference is double) {
      final values = Float64List(size);
      for (var mask = 0; mask < size; mask++) {
        values[mask] = mask & (1 << i) == 0 ? reference : value as double;
      }
      columns[name] = values;
    } else {
      columns[name] = List<String>.generate(
        size,
        (mask) => mask & (1 << i) == 0 ? reference as String : value as String,
      );
    }
  }
  final scored = await platform.score(
    SessionBatch(columns: columns, length: size),
  );
  final results = scored.results;
  if (analysis.modelSha256 != scored.modelSha256 ||
      results.length != size ||
      results.last.score != item.score) {
    throw const FormatException('Could not reproduce the original score.');
  }

  // Baseline Shapley values for the same rounded scores shown in the app.
  // For k other fields, each subset has weight 1 / (n * C(n-1, k)).
  final n = inputColumns.length;
  final weights = List.filled(n, 1.0 / n);
  for (var k = 1; k < n; k++) {
    weights[k] = weights[k - 1] * k / (n - k);
  }
  final counts = List.filled(size, 0);
  for (var mask = 1; mask < size; mask++) {
    counts[mask] = counts[mask >> 1] + (mask & 1);
  }
  final changes = <Contribution>[];
  for (final (i, name) in inputColumns.indexed) {
    final bit = 1 << i;
    var change = 0.0;
    for (var mask = 0; mask < size; mask++) {
      if (mask & bit != 0) continue;
      change +=
          weights[counts[mask]] *
          (results[mask | bit].score - results[mask].score);
    }
    changes.add(
      Contribution(name, (analysis.batch.columns[name] as List)[row], change),
    );
  }
  changes.sort((a, b) {
    final bySize = b.delta.abs().compareTo(a.delta.abs());
    return bySize != 0 ? bySize : a.field.compareTo(b.field);
  });
  return Explanation(results.first.score, changes);
}
