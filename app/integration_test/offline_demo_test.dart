import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:neuro_shield/main.dart';

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  const capture = bool.fromEnvironment('DEMO_SCREENSHOTS');

  testWidgets('The bundled Android model scores the built-in demo', (
    tester,
  ) async {
    await tester.pumpWidget(const NeuroShieldApp());
    await tester.pumpAndSettle();
    expect(find.text('Import CSV'), findsOneWidget);
    if (capture) {
      await binding.convertFlutterSurfaceToImage();
      await tester.pumpAndSettle();
      await binding.takeScreenshot('01-import');
    }

    await tester.tap(find.text('Try Demo'));
    await tester.pumpAndSettle();

    expect(find.text('6 records scanned'), findsOneWidget);
    expect(find.text('2 flagged for review'), findsOneWidget);
    expect(find.text('Alert cutoff 0.65'), findsOneWidget);
    expect(find.text('Showing 6 of 6'), findsOneWidget);
    if (capture) await binding.takeScreenshot('02-summary');

    await tester.ensureVisible(find.text('Flagged only'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Flagged only'));
    await tester.pumpAndSettle();
    expect(find.text('Showing 2 of 6'), findsOneWidget);
    await tester.scrollUntilVisible(find.text('Record 4'), 100);
    await tester.pumpAndSettle();
    expect(find.text('Record 2'), findsOneWidget);
    expect(find.text('Record 4'), findsOneWidget);
    expect(find.text('Below cutoff'), findsNothing);
    if (capture) await binding.takeScreenshot('03-flagged');
    await tester.ensureVisible(find.text('Record 2'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Record 2'));
    await tester.pumpAndSettle();
    expect(find.text('Why record 2 was flagged'), findsOneWidget);
    expect(find.text('Failed logins'), findsOneWidget);
    expect(find.text('Raised the score by 0.2116'), findsOneWidget);
    expect(find.text('Login attempts'), findsOneWidget);
    expect(find.text('IP reputation score'), findsOneWidget);
    if (capture) await binding.takeScreenshot('04-explanation');
  });
}
