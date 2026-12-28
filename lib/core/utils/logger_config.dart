import 'package:flutter/foundation.dart';
import 'package:logging/logging.dart';

class LoggerConfig {
  static void intiLogger() {
    // In release builds, disable diagnostic logging to Android logcat so user
    // food searches, barcodes, weight entries, and notes never leak to logs.
    Logger.root.level = kReleaseMode ? Level.OFF : Level.ALL;
    Logger.root.onRecord.listen((record) {
      if (!kReleaseMode) {
        debugPrint(
          '${record.level.name}: ${record.loggerName}: ${record.message}',
        );
      }
    });
  }
}
