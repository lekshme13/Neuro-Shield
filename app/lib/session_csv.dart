import 'dart:convert';
import 'dart:typed_data';

import 'package:csv/csv.dart';
import 'package:csv/csv_settings_autodetection.dart';

const maxCsvBytes = 2 * 1024 * 1024;
const maxCsvRecords = 5000;
const numericColumns = [
  'network_packet_size',
  'login_attempts',
  'session_duration',
  'ip_reputation_score',
  'failed_logins',
  'unusual_time_access',
];
const categoryColumns = ['protocol_type', 'encryption_used', 'browser_type'];
const inputColumns = [...numericColumns, ...categoryColumns];

class SessionBatch {
  const SessionBatch({required this.columns, required this.length});

  final Map<String, Object> columns;
  final int length;
}

SessionBatch parseSessionCsv(Uint8List bytes) {
  if (bytes.length > maxCsvBytes) {
    throw const FormatException('Choose a CSV file no larger than 2 MiB.');
  }

  final String csvText;
  try {
    csvText = utf8.decode(bytes);
  } on FormatException {
    throw const FormatException('Save the file as UTF-8 CSV and try again.');
  }

  final List<List<dynamic>> rows;
  try {
    rows = CsvToListConverter(
      shouldParseNumbers: false,
      allowInvalid: false,
      csvSettingsDetector: FirstOccurrenceSettingsDetector(
        eols: const ['\r\n', '\n'],
      ),
    ).convert(csvText);
  } on FormatException {
    throw const FormatException('The file contains malformed CSV.');
  }

  if (rows.length < 2) {
    throw const FormatException(
      'The CSV needs a header and at least one record.',
    );
  }
  final recordCount = rows.length - 1;
  if (recordCount > maxCsvRecords) {
    throw const FormatException('Choose a CSV with 5,000 records or fewer.');
  }

  final headers = rows.first.map((cell) => (cell as String).trim()).toList();
  if (headers.toSet().length != headers.length) {
    throw const FormatException('The CSV has duplicate column names.');
  }
  final missing = inputColumns
      .where((name) => !headers.contains(name))
      .toList();
  if (missing.isNotEmpty) {
    throw FormatException('Missing columns: ${missing.join(', ')}.');
  }

  final indices = {
    for (final name in inputColumns) name: headers.indexOf(name),
  };
  final numbers = {
    for (final name in numericColumns) name: Float64List(recordCount),
  };
  final categories = {for (final name in categoryColumns) name: <String>[]};
  final controlCharacter = RegExp(r'[\x00-\x1F\x7F]');

  for (var record = 1; record < rows.length; record++) {
    final row = rows[record];
    if (row.length != headers.length) {
      throw FormatException('Record $record has the wrong number of columns.');
    }

    for (final entry in numbers.entries) {
      final name = entry.key;
      final text = (row[indices[name]!] as String).trim();
      final value = double.tryParse(text);
      if (value == null || !value.isFinite || value < 0 || value > 1e12) {
        throw FormatException('Record $record needs a valid number for $name.');
      }
      if ((name == 'ip_reputation_score' && value > 1) ||
          (name == 'unusual_time_access' && value != 0 && value != 1)) {
        throw FormatException('Record $record has an out-of-range $name.');
      }
      entry.value[record - 1] = value;
    }

    for (final entry in categories.entries) {
      final name = entry.key;
      final text = (row[indices[name]!] as String).trim();
      if (text.isEmpty || text.length > 64 || controlCharacter.hasMatch(text)) {
        throw FormatException(
          'Record $record needs a valid category for $name.',
        );
      }
      entry.value.add(text);
    }
  }

  return SessionBatch(
    columns: {...numbers, ...categories},
    length: recordCount,
  );
}
