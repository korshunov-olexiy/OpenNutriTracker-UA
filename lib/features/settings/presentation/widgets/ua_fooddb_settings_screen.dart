import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:opennutritracker/core/data/fooddb/ua_fooddb_data_source.dart';
import 'package:opennutritracker/core/data/fooddb/ua_fooddb_models.dart';
import 'package:opennutritracker/core/data/fooddb/ua_offline_mode_controller.dart';
import 'package:opennutritracker/core/presentation/widgets/app_card.dart';
import 'package:opennutritracker/core/styles/dimens.dart';
import 'package:opennutritracker/core/utils/locator.dart';
import 'package:opennutritracker/features/settings/presentation/widgets/ua_retail_review_screen.dart';

/// Settings → UAFoodDB: displays local Ukrainian offline food catalog status,
/// lets the user toggle strict Offline-Only mode, inspect open-license
/// attribution, verify SQLite integrity, and browse built-in Ukrainian dishes.
class UAFoodDbSettingsScreen extends StatefulWidget {
  const UAFoodDbSettingsScreen({super.key});

  @override
  State<UAFoodDbSettingsScreen> createState() => _UAFoodDbSettingsScreenState();
}

class _UAFoodDbSettingsScreenState extends State<UAFoodDbSettingsScreen> {
  late final UAFoodDbDataSource _foodDb;
  late final UAOfflineModeController _offlineController;

  late UAFoodCatalogStats _stats;
  late bool _offlineOnly;
  List<UAFoodProduct> _recipes = const [];
  bool _showRecipes = false;

  @override
  void initState() {
    super.initState();
    _foodDb = locator<UAFoodDbDataSource>();
    _offlineController = locator<UAOfflineModeController>();
    _offlineOnly = _offlineController.isOfflineOnly;
    _stats = _foodDb.getCatalogStats();
  }

  Future<void> _toggleOfflineOnly(bool value) async {
    setState(() => _offlineOnly = value);
    await _offlineController.setOfflineOnly(value);
  }

  bool _busy = false;

  Future<bool> _confirm(String question, String action) async {
    return await showDialog<bool>(
          context: context,
          builder: (dialog) => AlertDialog(
            title: const Text('Персональний каталог'),
            content: Text(question),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialog, false),
                child: const Text('Скасувати'),
              ),
              TextButton(
                onPressed: () => Navigator.pop(dialog, true),
                child: Text(action),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> _changePersonal({bool remove = false}) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      if (remove) {
        final confirmed = await _confirm(
          'Видалити товари з персонального каталогу? Записи щоденника залишаться.',
          'Видалити',
        );
        if (!mounted || !confirmed) return;
        _foodDb.removePersonal();
      } else {
        final picked = await FilePicker.pickFile(
          type: FileType.custom,
          allowedExtensions: ['json'],
        );
        final path = picked?.path;
        if (!mounted || path == null) return;
        final catalog = await _foodDb.previewPersonalAsync(File(path));
        try {
          if (!mounted) return;
          if (catalog.count == 0) {
            throw const FormatException('Усі товари вже є в основній базі.');
          }
          final confirmed = await _confirm(
            'Товарів із КБЖВ — ${catalog.count}. '
            'Окремих назв для перевірки — ${catalog.pending}. '
            'Пропущено дублікатів — ${catalog.skipped}. '
            'Імпорт замінить попередній персональний каталог '
            'на цьому пристрої для всіх профілів.',
            'Імпортувати',
          );
          if (!mounted || !confirmed) return;
          _foodDb.replacePersonal(catalog);
        } finally {
          catalog.close();
        }
      }
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(remove ? 'Каталог видалено' : 'Товари імпортовано')),
      );
    } catch (error) {
      if (!mounted) return;
      final message = error is FormatException && error.source == null &&
              error.message.isNotEmpty
          ? error.message
          : 'Не вдалося обробити файл. Перевірте формат UAFoodDB та доступ.';
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(message)),
      );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _verifyIntegrity() {
    final ok = _foodDb.checkIntegrity();
    setState(() => _stats = _foodDb.getCatalogStats());
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          ok
              ? 'Перевірка цілісності UAFoodDB успішна (PRAGMA integrity_check: ok)'
              : 'Локальний каталог UAFoodDB не відкрито або пошкоджено',
        ),
      ),
    );
  }

  void _toggleRecipesList() {
    if (!_showRecipes && _recipes.isEmpty && _foodDb.isOpen) {
      _recipes = _foodDb.listByKind('recipe', limit: 60);
    }
    setState(() => _showRecipes = !_showRecipes);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final cs = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(title: const Text('UAFoodDB — локальний каталог')),
      body: ListView(
        padding: const EdgeInsets.all(Dimens.spacing16),
        children: [
          AppCard(
            padding: const EdgeInsets.symmetric(vertical: Dimens.spacing8),
            child: SwitchListTile(
              secondary: Icon(
                _offlineOnly ? Icons.cloud_off_rounded : Icons.cloud_done_rounded,
                color: cs.primary,
              ),
              title: const Text('Режим «Тільки офлайн»'),
              subtitle: Text(
                _offlineOnly
                    ? 'Увімкнено: пошук і сканер працюють виключно з локальною UAFoodDB без мережевих запитів.'
                    : 'Вимкнено: спершу шукаємо локально в UAFoodDB, а за відсутності результату — у зовнішніх базах.',
              ),
              value: _offlineOnly,
              onChanged: _toggleOfflineOnly,
            ),
          ),
          const SizedBox(height: Dimens.spacing16),
          AppCard(
            padding: const EdgeInsets.all(Dimens.spacing16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Персональний каталог магазинів',
                    style: theme.textTheme.titleMedium),
                const SizedBox(height: Dimens.spacing8),
                Text('Імпортовано товарів — ${_foodDb.personalCount}. '
                    'Виберіть файл *.personal.json до 24 МіБ. '
                    'Пошук за штрихкодом доступний для товарів із GTIN.'),
                const SizedBox(height: Dimens.spacing8),
                Wrap(
                  spacing: Dimens.spacing8,
                  children: [
                    Semantics(
                      identifier: 'import-personal-catalog',
                      child: FilledButton.tonalIcon(
                        onPressed: _busy || !_foodDb.isOpen
                            ? null
                            : () => _changePersonal(),
                        icon: const Icon(Icons.upload_file),
                        label: const Text('Імпортувати файл'),
                      ),
                    ),
                    if (_foodDb.reviewCount > 0)
                      Semantics(
                        identifier: 'open-retail-review',
                        child: TextButton(
                          onPressed: _busy ? null : () => Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => UARetailReviewScreen(catalog: _foodDb),
                            ),
                          ),
                          child: Text('Назви для перевірки (${_foodDb.reviewCount})'),
                        ),
                      ),
                    if (_foodDb.personalCount > 0 || _foodDb.reviewCount > 0)
                      Semantics(
                        identifier: 'remove-personal-catalog',
                        child: TextButton(
                          onPressed: _busy
                              ? null
                              : () => _changePersonal(remove: true),
                          child: const Text('Видалити каталог'),
                        ),
                      ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: Dimens.spacing16),
          AppCard(
            padding: const EdgeInsets.all(Dimens.spacing16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(
                      _stats.isOpen
                          ? Icons.verified_rounded
                          : Icons.warning_amber_rounded,
                      color: _stats.isOpen ? cs.primary : cs.error,
                    ),
                    const SizedBox(width: Dimens.spacing8),
                    Expanded(
                      child: Text(
                        _stats.isOpen
                            ? 'Локальна база SQLite + FTS5 активна'
                            : 'Локальна база не ініціалізована',
                        style: theme.textTheme.titleMedium,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: Dimens.spacing12),
                _StatRow(label: 'Версія каталогу', value: _stats.catalogVersion),
                _StatRow(label: 'Версія схеми', value: 'v${_stats.schemaVersion}'),
                _StatRow(label: 'Профіль збірки', value: _stats.profile),
                _StatRow(
                  label: 'Усього продуктів',
                  value: '${_stats.totalProducts}',
                ),
                _StatRow(
                  label: 'Фасовані продукти (зі штрихкодами)',
                  value: '${_stats.packagedCount} (${_stats.verifiedBarcodesCount} штрихкодів)',
                ),
                _StatRow(
                  label: 'Базові довідникові продукти',
                  value: '${_stats.basicCount}',
                ),
                _StatRow(
                  label: 'Українські страви (розрахункові)',
                  value: '${_stats.recipeCount}',
                ),
                const SizedBox(height: Dimens.spacing12),
                Wrap(
                  spacing: Dimens.spacing8,
                  runSpacing: Dimens.spacing8,
                  children: [
                    OutlinedButton.icon(
                      onPressed: _verifyIntegrity,
                      icon: const Icon(Icons.health_and_safety_rounded, size: 18),
                      label: const Text('Перевірити цілісність БД'),
                    ),
                    if (_stats.recipeCount > 0)
                      FilledButton.tonalIcon(
                        onPressed: _toggleRecipesList,
                        icon: Icon(
                          _showRecipes
                              ? Icons.expand_less_rounded
                              : Icons.restaurant_menu_rounded,
                          size: 18,
                        ),
                        label: Text(
                          _showRecipes
                              ? 'Сховати страви'
                              : 'Українські страви (${_stats.recipeCount})',
                        ),
                      ),
                  ],
                ),
              ],
            ),
          ),
          if (_showRecipes && _recipes.isNotEmpty) ...[
            const SizedBox(height: Dimens.spacing12),
            AppCard(
              padding: const EdgeInsets.all(Dimens.spacing12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Вбудовані українські страви (на 100 г)',
                    style: theme.textTheme.titleSmall,
                  ),
                  const SizedBox(height: Dimens.spacing8),
                  for (final dish in _recipes)
                    ListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text(dish.displayNameUk),
                      subtitle: Text(
                        'Ккал: ${dish.energyKcal?.toStringAsFixed(0) ?? "—"} • '
                        'Б: ${dish.proteinsG?.toStringAsFixed(1) ?? "—"} г • '
                        'Ж: ${dish.fatG?.toStringAsFixed(1) ?? "—"} г • '
                        'В: ${dish.carbohydratesG?.toStringAsFixed(1) ?? "—"} г',
                      ),
                    ),
                ],
              ),
            ),
          ],
          const SizedBox(height: Dimens.spacing16),
          AppCard(
            padding: const EdgeInsets.all(Dimens.spacing16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Джерела даних і ліцензії (Public Profile)',
                  style: theme.textTheme.titleMedium,
                ),
                const SizedBox(height: Dimens.spacing8),
                Text(
                  '• Open Food Facts — ліцензія ODbL 1.0 / DbCL 1.0 (фасовані продукти та штрихкоди українського ринку).\n'
                  '• USDA FoodData Central (SR Legacy та Foundation Foods) — суспільне надбання CC0 1.0 (базові продукти та мікронутрієнти).\n'
                  '• Українські страви — детерміновано розраховані з інгредієнтів USDA CC0 з урахуванням виходу готової страви.\n'
                  '• Алергени та добавки E-номерів — довідкові дані ЄС (Регламент 1169/2011) / EFSA / ВООЗ.',
                  style: theme.textTheme.bodySmall,
                ),
                const SizedBox(height: Dimens.spacing8),
                Text(
                  'Особистий щоденник і ваші власні продукти зберігаються окремо від каталогу UAFoodDB та ніколи не перезаписуються при оновленні бази.',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: cs.onSurfaceVariant,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _StatRow extends StatelessWidget {
  final String label;
  final String value;

  const _StatRow({required this.label, required this.value});

  @override
  Widget build(BuildContext context) {
    final style = Theme.of(context).textTheme.bodyMedium;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Expanded(child: Text(label, style: style)),
          Text(
            value,
            style: style?.copyWith(fontWeight: FontWeight.w600),
          ),
        ],
      ),
    );
  }
}
