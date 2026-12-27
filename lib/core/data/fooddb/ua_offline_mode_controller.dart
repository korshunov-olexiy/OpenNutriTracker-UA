import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

/// Persisted offline-only mode switch for OpenNutriTracker UA.
///
/// When enabled, all optional remote network queries (Open Food Facts remote
/// API, Supabase food backend, remote update checks) are bypassed while local
/// UAFoodDB search, barcode lookup, diary, recipes, and backups work 100%
/// offline.
class UAOfflineModeController {
  bool _offlineOnly;
  final String? _customStorageDir;

  UAOfflineModeController({
    bool initialOfflineOnly = false,
    String? customStorageDir,
  })  : _offlineOnly = initialOfflineOnly,
        _customStorageDir = customStorageDir;

  bool get isOfflineOnly => _offlineOnly;

  Future<void> load() async {
    try {
      final f = await _flagFile();
      if (f.existsSync()) {
        _offlineOnly = f.readAsStringSync().trim() == '1';
      }
    } catch (_) {
      // Keep default on read error
    }
  }

  Future<void> setOfflineOnly(bool enabled) async {
    _offlineOnly = enabled;
    try {
      final f = await _flagFile();
      await f.parent.create(recursive: true);
      await f.writeAsString(enabled ? '1' : '0', flush: true);
    } catch (_) {
      // In-memory state still updated cleanly
    }
  }

  Future<File> _flagFile() async {
    final dir = _customStorageDir ?? (await getApplicationSupportDirectory()).path;
    return File(p.join(dir, 'ua_offline_only.flag'));
  }
}
