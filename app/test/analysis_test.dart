import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/services.dart' show MethodChannel, PlatformException;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:neuro_shield/analysis_platform.dart';
import 'package:neuro_shield/main.dart';
import 'package:neuro_shield/review_report.dart';
import 'package:neuro_shield/session_csv.dart';

final header = inputColumns.join(',');
final modelHash = 'ac' * 32;
const record = '512,2,120,0.08,0,0,TCP,None,Chrome';
Uint8List asBytes(String csv) => Uint8List.fromList(utf8.encode(csv));

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('Reads CRLF and keeps the literal None category', () {
    final batch = parseSessionCsv(asBytes('$header\r\n$record\r\n'));
    expect(batch.length, 1);
    expect(batch.columns['encryption_used'], ['None']);
    expect(batch.columns['ip_reputation_score'], [0.08]);
  });

  test('Rejects bad headers, malformed rows, and unsafe numbers', () {
    final badInputs = [
      '${header.replaceFirst('protocol_type', 'browser_type')}\n$record',
      '${header.replaceFirst('protocol_type', 'unexpected')}\n$record',
      '$header\n${record.replaceFirst(',Chrome', '')}',
      '$header\n${record.replaceFirst('Chrome', '"Chrome')}',
      '$header\n${record.replaceFirst('0.08', 'Infinity')}',
      '$header\n${record.replaceFirst('0.08', '1.2')}',
    ];
    for (final input in badInputs) {
      expect(() => parseSessionCsv(asBytes(input)), throwsFormatException);
    }
    expect(
      () => parseSessionCsv(Uint8List(maxCsvBytes + 1)),
      throwsFormatException,
    );
    final tooMany = [
      header,
      ...List.filled(maxCsvRecords + 1, record),
    ].join('\n');
    expect(() => parseSessionCsv(asBytes(tooMany)), throwsFormatException);
  });

  test('Uses the inclusive 0.65 cutoff at four decimal places', () {
    expect(
      reviewScores([0.64994, 0.64999998, 0.65, 1.0000002])
          .map((item) => item.flagged),
      [false, true, true, true],
    );
    expect(() => reviewScores([double.nan]), throwsFormatException);
  });

  test(
    'Sends typed columns and reads scores through the Android channel',
    () async {
      const channel = MethodChannel('org.neuroshield/analysis');
      final messenger =
          TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(channel, (call) async {
        expect(call.method, 'score');
        final columns = call.arguments as Map;
        expect(columns['network_packet_size'], isA<Float64List>());
        expect(columns['encryption_used'], ['None']);
        return {
          'scores': Float64List.fromList([0.65]),
          'modelSha256': modelHash,
        };
      });
      addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
      final results = await const AndroidAnalysisPlatform().analyze(
        asBytes('$header\n$record'),
      );
      expect(results.results.single.flagged, isTrue);
      expect(results.modelSha256, modelHash);
    },
  );

  testWidgets('Import first, then summary and every record in source order', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final platform = _FakePlatform();
    await tester.pumpWidget(NeuroShieldApp(platform: platform));
    expect(find.widgetWithText(FilledButton, 'Import CSV'), findsOneWidget);
    expect(find.widgetWithText(OutlinedButton, 'Try Demo'), findsOneWidget);
    expect(find.text('All records'), findsNothing);

    await tester.tap(find.text('Import CSV'));
    await tester.pumpAndSettle();
    expect(find.text('CSV results'), findsOneWidget);
    expect(find.text('2 records scanned'), findsOneWidget);
    expect(find.text('1 flagged for review'), findsOneWidget);
    expect(find.text('Alert cutoff 0.65'), findsOneWidget);
    await tester.drag(find.byType(ListView), const Offset(0, -240));
    await tester.pumpAndSettle();
    final first = tester.getTopLeft(find.text('Record 1')).dy;
    final second = tester.getTopLeft(find.text('Record 2')).dy;
    expect(
      tester.getTopLeft(find.text('2 records scanned')).dy,
      lessThan(first),
    );
    expect(first, lessThan(second));
    expect(find.text('Below cutoff'), findsOneWidget);
    expect(find.text('Flagged for review'), findsOneWidget);
  });

  test(
    'Android receives the exact report bytes and handles cancellation',
    () async {
      const channel = MethodChannel('org.neuroshield/analysis');
      final messenger =
          TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
      final report = reviewReport(reviewScores([0.8]), modelHash);
      var cancelled = false;
      messenger.setMockMethodCallHandler(channel, (call) async {
        expect(call.method, 'saveReport');
        expect(call.arguments, orderedEquals(report));
        return cancelled ? null : true;
      });
      addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
      const platform = AndroidAnalysisPlatform();
      expect(await platform.saveReport(report), isTrue);
      cancelled = true;
      expect(await platform.saveReport(report), isFalse);
    },
  );

  testWidgets('Filter and sort keep original record numbers and full totals', (
    tester,
  ) async {
    // Keep the full list on screen to compare the rendered order.
    tester.view.physicalSize = const Size(430, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final platform = _FakePlatform([0.12, 0.65, 0.43, 0.93, 0.93]);
    await tester.pumpWidget(NeuroShieldApp(platform: platform));

    Future<void> tap(String label) async {
      await tester.tap(find.text(label).last);
      await tester.pumpAndSettle();
    }

    void expectRecords(List<int> numbers) {
      final titles = tester.widgetList<Text>(find.textContaining('Record '));
      expect(titles.map((t) => t.data), numbers.map((n) => 'Record $n'));
      expect(find.text('Showing ${numbers.length} of 5'), findsOneWidget);
      expect(find.text('5 records scanned'), findsOneWidget);
      expect(find.text('3 flagged for review'), findsOneWidget);
    }

    await tap('Import CSV');
    expectRecords([1, 2, 3, 4, 5]);
    await tap('Flagged only');
    expectRecords([2, 4, 5]);
    await tap('CSV order');
    await tap('Highest score');
    expectRecords([4, 5, 2]);
    await tap('Export CSV');
    expect(
      utf8.decode(platform.report!),
      'record,score,flagged,cutoff,model_sha256\r\n'
      '4,0.9300,true,0.65,$modelHash\r\n'
      '5,0.9300,true,0.65,$modelHash\r\n'
      '2,0.6500,true,0.65,$modelHash\r\n',
    );
    expect(find.text('CSV saved with 3 records.'), findsOneWidget);
    expect(find.text('0.9300'), findsNWidgets(2));
    expect(find.text('0.6500'), findsOneWidget);
    await tap('All records');
    expectRecords([4, 5, 2, 3, 1]);
    await tap('Highest score');
    await tap('CSV order');
    expectRecords([1, 2, 3, 4, 5]);
    expect(platform.analysisCount, 1);

    await tap('CSV order');
    await tap('Highest score');
    await tap('Flagged only');
    await tap('Try Demo');
    expectRecords([1, 2, 3, 4, 5]);
  });

  testWidgets(
    'Empty filter explains how many were flagged and can be cleared',
    (tester) async {
      tester.view.physicalSize = const Size(320, 840);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(
        NeuroShieldApp(platform: _FakePlatform([0.2, 0.4])),
      );
      await tester.tap(find.text('Try Demo'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Flagged only'));
      await tester.pumpAndSettle();
      expect(find.text('Showing 0 of 2'), findsOneWidget);
      expect(
        tester
            .widget<TextButton>(find.widgetWithText(TextButton, 'Export CSV'))
            .onPressed,
        isNull,
      );
      expect(find.text('No records were flagged for review.'), findsOneWidget);
      expect(find.textContaining('Record '), findsNothing);
      await tester.tap(find.text('All records'));
      await tester.pumpAndSettle();
      await tester.drag(find.byType(ListView), const Offset(0, -300));
      await tester.pumpAndSettle();
      expect(find.text('Record 1'), findsOneWidget);
      expect(find.text('Record 2'), findsOneWidget);
    },
  );
  test('Reports use fixed columns and reject empty or invalid exports', () {
    final results = reviewScores([0.12345, 0.65]);
    expect(
      utf8.decode(reviewReport(results, modelHash)),
      contains('1,0.1235,false,0.65,'),
    );
    expect(() => reviewReport([], modelHash), throwsFormatException);
    expect(() => reviewReport(results, '=invalid'), throwsFormatException);
    final largest = reviewScores(List.filled(maxCsvRecords, 1));
    expect(reviewReport(largest, modelHash).length, lessThan(maxCsvBytes));
  });

  testWidgets('Cancelled and failed saves preserve the analysis', (
    tester,
  ) async {
    final platform = _FakePlatform()..cancelSave = true;
    await tester.pumpWidget(NeuroShieldApp(platform: platform));
    await tester.tap(find.text('Try Demo'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Export CSV'));
    await tester.pumpAndSettle();
    expect(find.byType(SnackBar), findsNothing);
    platform.failSave = true;
    await tester.tap(find.text('Export CSV'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Could not save'), findsOneWidget);
    expect(find.text('2 records scanned'), findsOneWidget);
    expect(platform.analysisCount, 1);
  });
}

class _FakePlatform extends AnalysisPlatform {
  _FakePlatform([this.scores = const [0.12, 0.65]]);

  final List<double> scores;
  int analysisCount = 0;
  Uint8List? report;
  bool cancelSave = false;
  bool failSave = false;

  @override
  Future<bool> saveReport(Uint8List bytes) async {
    if (failSave) throw PlatformException(code: 'csv_write');
    report = bytes;
    return !cancelSave;
  }

  @override
  Future<Uint8List> pickCsv() async =>
      asBytes([header, ...List.filled(scores.length, record)].join('\n'));

  @override
  Future<Uint8List> loadDemo() => pickCsv();

  @override
  Future<ScoredBatch> analyze(Uint8List bytes) => score(parseSessionCsv(bytes));

  @override
  Future<ScoredBatch> score(SessionBatch batch) async {
    analysisCount++;
    expect(batch.length, scores.length);
    return ScoredBatch(batch, reviewScores(scores), modelHash);
  }
}
