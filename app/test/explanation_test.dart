import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:neuro_shield/analysis_platform.dart';
import 'package:neuro_shield/explanation.dart';
import 'package:neuro_shield/main.dart';
import 'package:neuro_shield/session_csv.dart';

final demo = File('assets/demo.csv').readAsBytesSync();
final fixture = jsonDecode(
  File('test/fixtures/demo_explanations.json').readAsStringSync(),
);
final hash = fixture['model_sha256'] as String;
final input = parseSessionCsv(demo);
final original = ScoredBatch(
  input,
  reviewScores([0.16, 0.99, 0.14, 0.99, 0.19, 0.20]),
  hash,
);

void main() {
  for (final number in [2, 4]) {
    test(
      'All field combinations and contributions match Python for record $number',
      () async {
        expect(referenceValues, fixture['reference']);
        final platform = _Replay(number);
        final e = await explainRecord(
          platform,
          original,
          original.results[number - 1],
        );
        expect(platform.calls, 1);
        expect(e.referenceScore, 0.13);
        final expected = fixture['records']['$number']['changes'];
        expect(e.contributions.length, 9);
        var total = e.referenceScore;
        for (final change in e.contributions) {
          expect(change.delta, closeTo(expected[change.field], 1e-10));
          total += change.delta;
        }
        expect(total, closeTo(0.99, 1e-10));
      },
    );
  }

  test('Explanation stops on a different model or original score', () async {
    for (final platform in [
      _Replay(2)..wrongModel = true,
      _Replay(2)..wrongScore = true,
    ]) {
      await expectLater(
        explainRecord(platform, original, original.results[1]),
        throwsFormatException,
      );
    }
  });

  testWidgets(
    'Filtered record opens its own three changes and closes without losing results',
    (tester) async {
      tester.view.physicalSize = const Size(360, 800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final platform = _Replay(4);
      await tester.pumpWidget(NeuroShieldApp(platform: platform));
      await tester.tap(find.text('Try Demo'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Flagged only'));
      await tester.tap(find.text('Flagged only'));
      await tester.pumpAndSettle();
      expect(platform.calls, 0);
      await tester.drag(find.byType(ListView), const Offset(0, -350));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Record 4'));
      await tester.pumpAndSettle();
      expect(find.text('Why record 4 was flagged'), findsOneWidget);
      expect(find.text('Failed logins'), findsOneWidget);
      expect(find.text('Value 3  ·  Reference 1'), findsOneWidget);
      expect(find.text('Raised the score by 0.2808'), findsOneWidget);
      expect(find.text('IP reputation score'), findsOneWidget);
      expect(find.text('Browser'), findsOneWidget);
      expect(find.text('Login attempts'), findsNothing);
      expect(find.textContaining('Raised the score by'), findsNWidgets(3));
      await tester.ensureVisible(find.text('Close'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Close'));
      await tester.pumpAndSettle();
      expect(find.text('Showing 2 of 6'), findsOneWidget);
      expect(platform.calls, 1);
    },
  );
}

// Replay ONNX scores only after checking every requested input against the demo.
class _Replay extends AnalysisPlatform {
  _Replay(this.number);
  final int number;
  int calls = 0;
  bool wrongModel = false;
  bool wrongScore = false;

  @override
  Future<Uint8List?> pickCsv() async => null;
  @override
  Future<bool> saveReport(Uint8List bytes) async => false;
  @override
  Future<Uint8List> loadDemo() async => demo;
  @override
  Future<ScoredBatch> analyze(Uint8List bytes) async => original;
  @override
  Future<ScoredBatch> score(SessionBatch batch) async {
    calls++;
    expect(batch.length, 512);
    for (final (index, name) in inputColumns.indexed) {
      final column = batch.columns[name] as List;
      final actual = (input.columns[name] as List)[number - 1];
      expect(
        column,
        orderedEquals(
          List.generate(
            512,
            (mask) => (mask >> index).isOdd ? actual : referenceValues[name],
          ),
        ),
      );
    }
    final units = fixture['records']['$number']['scores_x10000'] as List;
    final values = units.cast<int>().map((u) => u / 10000).toList();
    if (wrongScore) values.last = 0.8;
    return ScoredBatch(
      batch,
      reviewScores(values),
      wrongModel ? '0' * 64 : hash,
    );
  }
}
