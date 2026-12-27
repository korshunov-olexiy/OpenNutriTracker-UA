import 'package:flutter/material.dart';
import 'package:opennutritracker/core/data/fooddb/ua_fooddb_data_source.dart';
import 'package:opennutritracker/core/data/fooddb/ua_fooddb_models.dart';
import 'package:opennutritracker/core/presentation/widgets/app_card.dart';
import 'package:opennutritracker/core/styles/dimens.dart';
import 'package:opennutritracker/core/utils/locator.dart';

/// Displays UAFoodDB trust status, source provenance, allergen declaration
/// (explicitly distinguishing "unknown" from "allergen-free"), EFSA/WHO
/// E-additives, ingredients, recipe breakdown, and an offline product
/// comparison launcher.
class UAFoodDbDetailCard extends StatelessWidget {
  final UAFoodProduct product;

  const UAFoodDbDetailCard({super.key, required this.product});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final cs = theme.colorScheme;

    final containsAllergens = product.allergens
        .where((a) => a.presenceType == 'contains')
        .toList(growable: false);
    final traceAllergens = product.allergens
        .where((a) => a.presenceType == 'may_contain')
        .toList(growable: false);

    return AppCard(
      padding: const EdgeInsets.all(Dimens.spacing16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.verified_user_outlined, size: 18, color: cs.primary),
              const SizedBox(width: Dimens.spacing8),
              Expanded(
                child: Text(
                  'UAFoodDB • Паспорт продукту',
                  style: theme.textTheme.titleSmall?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              _TrustBadge(status: product.trustStatus),
            ],
          ),
          const SizedBox(height: Dimens.spacing8),
          Text(
            [
              if (product.primarySourceName != null)
                'Джерело: ${product.primarySourceName}',
              if (product.verifiedAt != null)
                'Оновлено: ${product.verifiedAt}',
              if (product.primaryBarcode != null)
                'Штрихкод: ${product.primaryBarcode}',
            ].join(' • '),
            style: theme.textTheme.bodySmall?.copyWith(
              color: cs.onSurfaceVariant,
            ),
          ),
          const SizedBox(height: Dimens.spacing12),
          Text(
            'Алергени',
            style: theme.textTheme.labelLarge,
          ),
          const SizedBox(height: Dimens.spacing4),
          if (!product.hasKnownAllergenDeclaration)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(Dimens.spacing8),
              decoration: BoxDecoration(
                color: cs.surfaceContainerHighest.withValues(alpha: 0.6),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Text(
                'Немає інформації про алергени в базі. Це не означає, що продукт не містить алергенів — завжди перевіряйте склад на упаковці.',
                style: theme.textTheme.bodySmall,
              ),
            )
          else ...[
            if (containsAllergens.isNotEmpty)
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  for (final a in containsAllergens)
                    Chip(
                      visualDensity: VisualDensity.compact,
                      label: Text('Містить: ${a.nameUk}'),
                    ),
                ],
              ),
            if (traceAllergens.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final a in traceAllergens)
                      Chip(
                        visualDensity: VisualDensity.compact,
                        label: Text('Сліди: ${a.nameUk}'),
                      ),
                  ],
                ),
              ),
          ],
          if (product.additives.isNotEmpty) ...[
            const SizedBox(height: Dimens.spacing12),
            Text(
              'Харчові добавки (EFSA / ВООЗ)',
              style: theme.textTheme.labelLarge,
            ),
            const SizedBox(height: Dimens.spacing4),
            for (final add in product.additives)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Text(
                  '• ${add.code} — ${add.nameUk}'
                  '${add.functionalClass != null ? ' (${add.functionalClass})' : ''}'
                  ' • EFSA: ${add.efsaStatus}'
                  '${add.whoAdi != null ? ' • ВООЗ ADI: ${add.whoAdi}' : ''}',
                  style: theme.textTheme.bodySmall,
                ),
              ),
          ],
          if (product.ingredientsText != null &&
              product.ingredientsText!.trim().isNotEmpty) ...[
            const SizedBox(height: Dimens.spacing12),
            Text('Склад', style: theme.textTheme.labelLarge),
            const SizedBox(height: Dimens.spacing4),
            Text(
              product.ingredientsText!,
              style: theme.textTheme.bodySmall,
            ),
          ],
          if (product.recipeIngredients.isNotEmpty) ...[
            const SizedBox(height: Dimens.spacing12),
            Text('Складники страви (розрахунок)', style: theme.textTheme.labelLarge),
            const SizedBox(height: Dimens.spacing4),
            for (final ing in product.recipeIngredients)
              Text(
                '• ${ing.ingredientNameUk}: ${ing.netWeightG.toStringAsFixed(0)} г',
                style: theme.textTheme.bodySmall,
              ),
          ],
          const SizedBox(height: Dimens.spacing12),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: OutlinedButton.icon(
              onPressed: () => _openCompareSheet(context),
              icon: const Icon(Icons.compare_arrows_rounded, size: 18),
              label: const Text('Порівняти з іншим продуктом'),
            ),
          ),
        ],
      ),
    );
  }

  void _openCompareSheet(BuildContext context) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (_) => UAProductCompareSheet(baseProduct: product),
    );
  }
}

class _TrustBadge extends StatelessWidget {
  final UAFoodTrustStatus status;

  const _TrustBadge({required this.status});

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final Color bg;
    final Color fg;
    switch (status) {
      case UAFoodTrustStatus.verifiedLabel:
      case UAFoodTrustStatus.manufacturer:
      case UAFoodTrustStatus.reference:
        bg = cs.primaryContainer;
        fg = cs.onPrimaryContainer;
      case UAFoodTrustStatus.calculated:
      case UAFoodTrustStatus.estimated:
        bg = cs.secondaryContainer;
        fg = cs.onSecondaryContainer;
      case UAFoodTrustStatus.needsReview:
      case UAFoodTrustStatus.conflicting:
        bg = cs.errorContainer;
        fg = cs.onErrorContainer;
      case UAFoodTrustStatus.noInfo:
      case UAFoodTrustStatus.unverified:
        bg = cs.surfaceContainerHighest;
        fg = cs.onSurfaceVariant;
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Text(
        status.labelUk,
        style: Theme.of(context).textTheme.labelSmall?.copyWith(color: fg),
      ),
    );
  }
}

/// Offline side-by-side comparison of two UAFoodDB products per 100 g / 100 ml.
class UAProductCompareSheet extends StatefulWidget {
  final UAFoodProduct baseProduct;

  const UAProductCompareSheet({super.key, required this.baseProduct});

  @override
  State<UAProductCompareSheet> createState() => _UAProductCompareSheetState();
}

class _UAProductCompareSheetState extends State<UAProductCompareSheet> {
  final _searchController = TextEditingController();
  List<UAFoodProduct> _candidates = const [];
  UAFoodProduct? _other;

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  void _onSearchChanged(String query) {
    final db = locator<UAFoodDbDataSource>();
    if (!db.isOpen || query.trim().length < 2) {
      setState(() => _candidates = const []);
      return;
    }
    final hits = db
        .searchByText(query, limit: 10)
        .where((p) => p.id != widget.baseProduct.id)
        .toList(growable: false);
    setState(() => _candidates = hits);
  }

  String _fmt(double? v, {int digits = 1}) =>
      v == null ? '—' : v.toStringAsFixed(digits);

  String _delta(double? a, double? b, {int digits = 1}) {
    if (a == null || b == null) return '—';
    final d = b - a;
    final sign = d > 0 ? '+' : '';
    return '$sign${d.toStringAsFixed(digits)}';
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final a = widget.baseProduct;
    final b = _other;

    return DraggableScrollableSheet(
      expand: false,
      initialChildSize: 0.8,
      minChildSize: 0.5,
      maxChildSize: 0.95,
      builder: (context, scrollController) => Padding(
        padding: const EdgeInsets.all(Dimens.spacing16),
        child: ListView(
          controller: scrollController,
          children: [
            Text(
              'Порівняння продуктів (на 100 г/мл)',
              style: theme.textTheme.titleMedium?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: Dimens.spacing8),
            Text(
              'Базовий: ${a.displayNameUk}',
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: Dimens.spacing12),
            TextField(
              controller: _searchController,
              decoration: InputDecoration(
                prefixIcon: const Icon(Icons.search_rounded),
                hintText: 'Знайти другий продукт у UAFoodDB...',
                border: const OutlineInputBorder(),
                suffixIcon: _other != null
                    ? IconButton(
                        icon: const Icon(Icons.clear_rounded),
                        onPressed: () {
                          _searchController.clear();
                          setState(() {
                            _other = null;
                            _candidates = const [];
                          });
                        },
                      )
                    : null,
              ),
              onChanged: _onSearchChanged,
            ),
            if (b == null && _candidates.isNotEmpty) ...[
              const SizedBox(height: Dimens.spacing8),
              for (final item in _candidates)
                ListTile(
                  dense: true,
                  title: Text(item.displayNameUk),
                  subtitle: Text(
                    '${item.energyKcal?.toStringAsFixed(0) ?? "—"} ккал • '
                    'Б ${item.proteinsG?.toStringAsFixed(1) ?? "—"} • '
                    'Ж ${item.fatG?.toStringAsFixed(1) ?? "—"} • '
                    'В ${item.carbohydratesG?.toStringAsFixed(1) ?? "—"}',
                  ),
                  onTap: () => setState(() => _other = item),
                ),
            ],
            if (b != null) ...[
              const SizedBox(height: Dimens.spacing16),
              DataTable(
                columnSpacing: 12,
                horizontalMargin: 4,
                columns: [
                  const DataColumn(label: Text('Показник')),
                  DataColumn(
                    label: SizedBox(
                      width: 72,
                      child: Text(
                        a.displayNameUk,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  ),
                  DataColumn(
                    label: SizedBox(
                      width: 72,
                      child: Text(
                        b.displayNameUk,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  ),
                  const DataColumn(label: Text('Різниця')),
                ],
                rows: [
                  _row('Ккал', _fmt(a.energyKcal, digits: 0), _fmt(b.energyKcal, digits: 0), _delta(a.energyKcal, b.energyKcal, digits: 0)),
                  _row('Білки, г', _fmt(a.proteinsG), _fmt(b.proteinsG), _delta(a.proteinsG, b.proteinsG)),
                  _row('Жири, г', _fmt(a.fatG), _fmt(b.fatG), _delta(a.fatG, b.fatG)),
                  _row('Насич. ж., г', _fmt(a.saturatedFatG), _fmt(b.saturatedFatG), _delta(a.saturatedFatG, b.saturatedFatG)),
                  _row('Вуглеводи, г', _fmt(a.carbohydratesG), _fmt(b.carbohydratesG), _delta(a.carbohydratesG, b.carbohydratesG)),
                  _row('Цукри, г', _fmt(a.sugarsG), _fmt(b.sugarsG), _delta(a.sugarsG, b.sugarsG)),
                  _row('Клітковина, г', _fmt(a.fiberG), _fmt(b.fiberG), _delta(a.fiberG, b.fiberG)),
                  _row('Сіль, г', _fmt(a.saltG, digits: 2), _fmt(b.saltG, digits: 2), _delta(a.saltG, b.saltG, digits: 2)),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  DataRow _row(String label, String v1, String v2, String diff) {
    return DataRow(
      cells: [
        DataCell(Text(label)),
        DataCell(Text(v1)),
        DataCell(Text(v2)),
        DataCell(Text(diff)),
      ],
    );
  }
}
