import 'dart:io';

import 'package:integration_test/integration_test_driver.dart';

const screens = {'01-import', '02-summary', '03-flagged', '04-explanation'};

Future<void> main() => integrationDriver(responseDataCallback: saveDemoScreens);

Future<void> saveDemoScreens(Map<String, dynamic>? data) async {
  final images = data?['screenshots'] as List?;
  if (images == null || images.length != screens.length) {
    throw StateError(
      'Expected four demo screenshots. Use DEMO_SCREENSHOTS=true.',
    );
  }
  final validated = <String, List<int>>{};
  for (final image in images) {
    final name = image['screenshotName'] as String;
    final bytes = (image['bytes'] as List).cast<int>();
    if (!screens.contains(name) ||
        validated.containsKey(name) ||
        bytes.length < 24 ||
        bytes.take(8).join(',') != '137,80,78,71,13,10,26,10') {
      throw StateError('Unexpected or invalid Android screenshot.');
    }
    validated[name] = bytes;
  }
  final folder = await Directory('build/demo-screens').create(recursive: true);
  for (final entry in validated.entries) {
    await File('${folder.path}/${entry.key}.png').writeAsBytes(entry.value);
  }
  stdout.writeln('Saved four Android screenshots to ${folder.absolute.path}');
}
