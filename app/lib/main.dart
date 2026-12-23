import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'analysis_platform.dart';
import 'explanation_sheet.dart';
import 'review_report.dart';
import 'session_csv.dart';

void main() => runApp(const NeuroShieldApp());

class NeuroShieldApp extends StatelessWidget {
  const NeuroShieldApp({
    super.key,
    this.platform = const AndroidAnalysisPlatform(),
  });

  final AnalysisPlatform platform;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Neuro Shield',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xff1b6255)),
        useMaterial3: true,
      ),
      home: _AnalysisPage(platform: platform),
    );
  }
}

class _AnalysisPage extends StatefulWidget {
  const _AnalysisPage({required this.platform});

  final AnalysisPlatform platform;

  @override
  State<_AnalysisPage> createState() => _AnalysisPageState();
}

enum _RecordOrder { csv, highestScore }

class _AnalysisPageState extends State<_AnalysisPage> {
  bool _busy = false;
  String? _error;
  String _source = '';
  ScoredBatch? _analysis;
  List<SessionResult> get _results => _analysis?.results ?? const [];
  bool _flaggedOnly = false;
  _RecordOrder _order = _RecordOrder.csv;

  List<SessionResult> get _visibleResults {
    if (!_flaggedOnly && _order == _RecordOrder.csv) return _results;
    final records = _flaggedOnly
        ? _results.where((item) => item.flagged).toList()
        : _results.toList();
    if (_order == _RecordOrder.csv) return records;

    records.sort((a, b) {
      final byScore = b.score.compareTo(a.score);
      return byScore != 0 ? byScore : a.record.compareTo(b.record);
    });
    return records;
  }

  Future<void> _analyze({required bool demo}) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final bytes = demo
          ? await widget.platform.loadDemo()
          : await widget.platform.pickCsv();
      if (!mounted || bytes == null) return;
      final results = await widget.platform.analyze(bytes);
      if (!mounted) return;
      setState(() {
        _source = demo ? 'Demo results' : 'CSV results';
        _analysis = results;
        _flaggedOnly = false;
        _order = _RecordOrder.csv;
      });
    } on FormatException catch (error) {
      _showError(error.message);
    } on PlatformException catch (error) {
      _showError(error.message ?? 'The analysis could not finish. Try again.');
    } on MissingPluginException {
      _showError('Run the Android app to analyze records on your device.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _showError(String message) {
    if (!mounted) return;
    setState(() {
      _error = message;
      _analysis = null;
    });
  }

  Future<void> _export(List<SessionResult> visible) async {
    final analysis = _analysis;
    if (_busy || analysis == null || visible.isEmpty) return;
    setState(() => _busy = true);
    try {
      final saved = await widget.platform.saveReport(
        reviewReport(visible, analysis.modelSha256),
      );
      if (saved) {
        final unit = visible.length == 1 ? 'record' : 'records';
        _notify('CSV saved with ${visible.length} $unit.');
      }
    } on Exception {
      _notify('Could not save the report. Try another location.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _notify(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message)));
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final flaggedCount = _results.where((item) => item.flagged).length;
    final visible = _visibleResults;
    return Scaffold(
      appBar: AppBar(title: const Text('Neuro Shield')),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 760),
            child: ListView.builder(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
              itemCount: visible.length + 1,
              itemBuilder: (context, index) {
                if (index != 0) {
                  final item = visible[index - 1];
                  return ListTile(
                    onTap: item.flagged && !_busy
                        ? () => showExplanation(
                            context,
                            widget.platform,
                            _analysis!,
                            item,
                          )
                        : null,
                    contentPadding: EdgeInsets.zero,
                    leading: Icon(
                      item.flagged
                          ? Icons.flag_outlined
                          : Icons.remove_circle_outline,
                      color: item.flagged ? theme.colorScheme.primary : null,
                    ),
                    title: Text('Record ${item.record}'),
                    subtitle: item.flagged
                        ? Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              const Text('Flagged for review'),
                              Text(
                                'Why flagged?',
                                style: theme.textTheme.labelLarge?.copyWith(
                                  color: theme.colorScheme.primary,
                                ),
                              ),
                            ],
                          )
                        : const Text('Below cutoff'),
                    trailing: Text(
                      item.score.toStringAsFixed(4),
                      semanticsLabel: 'Model score ${item.score}',
                    ),
                  );
                }
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Analyze network sessions',
                      style: theme.textTheme.headlineSmall,
                    ),
                    const SizedBox(height: 8),
                    const Text(
                      'Import a CSV to find records to review. Analysis runs on this device.',
                    ),
                    const SizedBox(height: 16),
                    Wrap(
                      spacing: 12,
                      runSpacing: 8,
                      children: [
                        FilledButton.icon(
                          onPressed: _busy ? null : () => _analyze(demo: false),
                          icon: const Icon(Icons.file_open_outlined),
                          label: const Text('Import CSV'),
                        ),
                        OutlinedButton(
                          onPressed: _busy ? null : () => _analyze(demo: true),
                          child: const Text('Try Demo'),
                        ),
                      ],
                    ),
                    ExpansionTile(
                      title: const Text('CSV format'),
                      tilePadding: EdgeInsets.zero,
                      childrenPadding: const EdgeInsets.only(bottom: 12),
                      expandedCrossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text('UTF-8 CSV. Up to 2 MiB and 5,000 records.'),
                        const SizedBox(height: 8),
                        SelectableText(inputColumns.join(', ')),
                      ],
                    ),
                    if (_busy)
                      const LinearProgressIndicator(
                        semanticsLabel: 'Analysis in progress',
                      ),
                    if (_error case final message?)
                      Semantics(
                        liveRegion: true,
                        child: Text(
                          message,
                          style: TextStyle(color: theme.colorScheme.error),
                        ),
                      ),
                    if (_results.isNotEmpty) ...[
                      const SizedBox(height: 20),
                      SizedBox(
                        width: double.infinity,
                        child: Wrap(
                          alignment: WrapAlignment.spaceBetween,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            Text(_source, style: theme.textTheme.titleLarge),
                            TextButton.icon(
                              onPressed: _busy || visible.isEmpty
                                  ? null
                                  : () => _export(visible),
                              icon: const Icon(Icons.download_outlined),
                              label: const Text('Export CSV'),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 8),
                      Semantics(
                        liveRegion: true,
                        child: Container(
                          width: double.infinity,
                          padding: const EdgeInsets.all(16),
                          decoration: BoxDecoration(
                            color: theme.colorScheme.surfaceContainerHigh,
                            borderRadius: BorderRadius.circular(16),
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('${_results.length} records scanned'),
                              Text('$flaggedCount flagged for review'),
                              const Text('Alert cutoff $alertCutoff'),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                      _reviewControls(visible.length),
                    ],
                  ],
                );
              },
            ),
          ),
        ),
      ),
    );
  }

  Widget _reviewControls(int count) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 8,
          children: [
            ChoiceChip(
              label: const Text('All records'),
              selected: !_flaggedOnly,
              onSelected: (_) => setState(() => _flaggedOnly = false),
            ),
            ChoiceChip(
              label: const Text('Flagged only'),
              selected: _flaggedOnly,
              onSelected: (_) => setState(() => _flaggedOnly = true),
            ),
          ],
        ),
        SizedBox(
          width: double.infinity,
          child: Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 12,
            children: [
              Semantics(
                liveRegion: true,
                child: Text('Showing $count of ${_results.length}'),
              ),
              DropdownButton<_RecordOrder>(
                value: _order,
                items: const [
                  DropdownMenuItem(
                    value: _RecordOrder.csv,
                    child: Text('CSV order'),
                  ),
                  DropdownMenuItem(
                    value: _RecordOrder.highestScore,
                    child: Text('Highest score'),
                  ),
                ],
                onChanged: (value) {
                  if (value != null) setState(() => _order = value);
                },
              ),
            ],
          ),
        ),
        if (count == 0)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 12),
            child: Text('No records were flagged for review.'),
          ),
      ],
    );
  }
}
