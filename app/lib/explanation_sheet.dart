import 'package:material_ui/material_ui.dart';

import 'analysis_platform.dart';
import 'explanation.dart';

const _labels = {
  'network_packet_size': 'Network packet size',
  'login_attempts': 'Login attempts',
  'session_duration': 'Session duration',
  'ip_reputation_score': 'IP reputation score',
  'failed_logins': 'Failed logins',
  'unusual_time_access': 'Unusual access time',
  'protocol_type': 'Protocol',
  'encryption_used': 'Encryption',
  'browser_type': 'Browser',
};

Future<void> showExplanation(
  BuildContext context,
  AnalysisPlatform platform,
  ScoredBatch analysis,
  SessionResult item,
) {
  final future = explainRecord(platform, analysis, item);
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    showDragHandle: true,
    builder: (context) {
      final theme = Theme.of(context);
      return SafeArea(
        top: false,
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(24, 0, 24, 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                'Why record ${item.record} was flagged',
                style: theme.textTheme.titleLarge,
              ),
              const SizedBox(height: 8),
              Text(
                'Its score of ${item.score.toStringAsFixed(4)} met the review cutoff of $alertCutoff.',
              ),
              const SizedBox(height: 16),
              FutureBuilder<Explanation>(
                future: future,
                builder: (context, snapshot) {
                  if (snapshot.hasError) {
                    return const Text(
                      'Could not verify this explanation. Your original results are still available.',
                    );
                  }
                  final explanation = snapshot.data;
                  if (explanation == null) {
                    return const LinearProgressIndicator(
                      semanticsLabel: 'Checking score changes',
                    );
                  }
                  final changes = explanation.contributions;
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Three biggest score changes',
                        style: theme.textTheme.titleMedium,
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'The reference score is ${explanation.referenceScore.toStringAsFixed(4)}. '
                        'It uses typical values from training records labeled normal.',
                      ),
                      for (final change in changes.take(3)) _ChangeRow(change),
                      const SizedBox(height: 12),
                      const Text(
                        'The model compared all nine fields in different combinations. '
                        'Only the three largest changes are shown. A flag alone cannot confirm an attack.',
                      ),
                    ],
                  );
                },
              ),
              const SizedBox(height: 16),
              FilledButton(
                onPressed: () => Navigator.pop(context),
                child: const Text('Close'),
              ),
            ],
          ),
        ),
      );
    },
  );
}

class _ChangeRow extends StatelessWidget {
  const _ChangeRow(this.change);
  final Contribution change;

  String _format(Object value) {
    if (value is! double) return value.toString();
    return value.toStringAsFixed(4).replaceFirst(RegExp(r'\.?0+$'), '');
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final amount = change.delta.abs().toStringAsFixed(4);
    final direction = change.delta > 0 ? 'Raised' : 'Lowered';
    final effect = amount == '0.0000'
        ? 'No visible change'
        : '$direction the score by $amount';
    return Padding(
      padding: const EdgeInsets.only(top: 14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(_labels[change.field]!, style: theme.textTheme.titleSmall),
          Text(
            'Value ${_format(change.value)}  ·  Reference ${_format(referenceValues[change.field]!)}',
            style: theme.textTheme.bodySmall,
          ),
          Text(
            effect,
            style: theme.textTheme.bodyMedium?.copyWith(
              color: theme.colorScheme.primary,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }
}
