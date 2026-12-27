import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:cryptography/cryptography.dart';
import 'package:opennutritracker/core/data/fooddb/ua_fooddb_data_source.dart';
import 'package:sqlite3/sqlite3.dart';

class CatalogUpdateException implements Exception {
  final String code;
  final String message;

  const CatalogUpdateException(this.code, this.message);

  @override
  String toString() => 'CatalogUpdateException($code): $message';
}

class UAFoodCatalogManifest {
  final String schemaVersion;
  final String catalogVersion;
  final String distributionScope;
  final String minCompatibleAppVersion;
  final int recordCount;
  final int sqliteSizeBytes;
  final String sqliteSha256;
  final String? compressedSha256;
  final String? signatureBase64;

  const UAFoodCatalogManifest({
    required this.schemaVersion,
    required this.catalogVersion,
    required this.distributionScope,
    required this.minCompatibleAppVersion,
    required this.recordCount,
    required this.sqliteSizeBytes,
    required this.sqliteSha256,
    this.compressedSha256,
    this.signatureBase64,
  });

  factory UAFoodCatalogManifest.fromJson(Map<String, dynamic> json) {
    return UAFoodCatalogManifest(
      schemaVersion: json['schema_version'] as String,
      catalogVersion: json['catalog_version'] as String,
      distributionScope: json['distribution_scope'] as String,
      minCompatibleAppVersion:
          (json['min_compatible_app_version'] as String?) ?? '2.7.0',
      recordCount: (json['record_count'] as num).toInt(),
      sqliteSizeBytes: (json['sqlite_size_bytes'] as num).toInt(),
      sqliteSha256: (json['sqlite_sha256'] as String).toLowerCase(),
      compressedSha256: (json['compressed_sha256'] as String?)?.toLowerCase(),
      signatureBase64: json['signature'] as String?,
    );
  }

  /// Canonical message signed by the offline Ed25519 release key.
  List<int> canonicalSigningPayload() => utf8.encode(
        'uafooddb|$schemaVersion|$catalogVersion|$distributionScope|$sqliteSha256|$sqliteSizeBytes',
      );
}

/// Verified, atomic catalog updater for UAFoodDB.
///
/// Enforces:
/// 1. Ed25519 digital signature verification against a trusted public key
///    (SHA-256 alone is NEVER treated as sufficient provenance proof).
/// 2. Decompression size guard (anti-gzip-bomb).
/// 3. SHA-256 verification on both compressed & uncompressed payloads.
/// 4. SQLite `PRAGMA integrity_check` + schema `user_version` + required tables.
/// 5. Atomic file replacement with automatic rollback on error.
/// 6. Zero interaction with Hive personal diary files.
class UACatalogUpdater {
  static const int maxUncompressedBytes = 350 * 1024 * 1024; // 350 MiB cap

  final List<int> trustedPublicKeyBytes;
  final Ed25519 _ed25519 = Ed25519();

  UACatalogUpdater({required this.trustedPublicKeyBytes});

  Future<bool> verifyManifestSignature(UAFoodCatalogManifest manifest) async {
    final sigB64 = manifest.signatureBase64;
    if (sigB64 == null || sigB64.isEmpty) return false;
    try {
      final sigBytes = base64Decode(sigB64);
      final pubKey = SimplePublicKey(
        trustedPublicKeyBytes,
        type: KeyPairType.ed25519,
      );
      return await _ed25519.verify(
        manifest.canonicalSigningPayload(),
        signature: Signature(sigBytes, publicKey: pubKey),
      );
    } catch (_) {
      return false;
    }
  }

  /// Validates and atomically installs a downloaded `.sqlite.gz` catalog
  /// alongside [manifest], rolling back to the previous DB on any failure.
  Future<void> installSignedUpdate({
    required UAFoodCatalogManifest manifest,
    required List<int> compressedBytes,
    required String targetDbPath,
    UAFoodDbDataSource? liveDataSource,
  }) async {
    if (manifest.distributionScope != 'public') {
      throw const CatalogUpdateException(
        'invalid_scope',
        'Only public-scope catalogs may be installed via remote updates.',
      );
    }

    // 1. Cryptographic signature check (mandatory)
    final sigOk = await verifyManifestSignature(manifest);
    if (!sigOk) {
      throw const CatalogUpdateException(
        'invalid_signature',
        'Catalog Ed25519 digital signature verification failed.',
      );
    }

    // 2. Compressed SHA-256 check
    if (manifest.compressedSha256 != null) {
      final actualGzHash = sha256.convert(compressedBytes).toString();
      if (actualGzHash != manifest.compressedSha256) {
        throw const CatalogUpdateException(
          'compressed_hash_mismatch',
          'Downloaded compressed catalog checksum mismatch.',
        );
      }
    }

    // 3. Safe decompression with archive-bomb cap
    if (manifest.sqliteSizeBytes <= 0 ||
        manifest.sqliteSizeBytes > maxUncompressedBytes) {
      throw const CatalogUpdateException(
        'size_limit_exceeded',
        'Catalog uncompressed size exceeds safety threshold.',
      );
    }

    final rawBytes = gzip.decode(compressedBytes);
    if (rawBytes.length > maxUncompressedBytes) {
      throw const CatalogUpdateException(
        'archive_bomb_detected',
        'Decompressed catalog exceeded safety byte limit.',
      );
    }

    // 4. Uncompressed SHA-256 check
    final actualSqliteHash = sha256.convert(rawBytes).toString();
    if (actualSqliteHash != manifest.sqliteSha256) {
      throw const CatalogUpdateException(
        'sqlite_hash_mismatch',
        'Uncompressed SQLite catalog checksum mismatch.',
      );
    }

    final targetFile = File(targetDbPath);
    await targetFile.parent.create(recursive: true);
    final stagingFile = File('$targetDbPath.staging');
    final backupFile = File('$targetDbPath.bak');

    await stagingFile.writeAsBytes(rawBytes, flush: true);

    // 5. SQLite integrity & schema validation on staging file
    try {
      final db = sqlite3.open(stagingFile.path, mode: OpenMode.readOnly);
      try {
        final integrity = db.select('PRAGMA integrity_check;').first.values.first;
        if (integrity != 'ok') {
          throw CatalogUpdateException(
            'sqlite_corrupt',
            'SQLite integrity_check failed: $integrity',
          );
        }
        final userVersion =
            (db.select('PRAGMA user_version;').first.values.first as num).toInt();
        if (userVersion < 1) {
          throw const CatalogUpdateException(
            'invalid_schema',
            'Catalog schema user_version is invalid.',
          );
        }
        final tables = db
            .select("SELECT name FROM sqlite_master WHERE type IN ('table','view')")
            .map((r) => r['name'] as String)
            .toSet();
        for (final req in const [
          'products',
          'product_barcodes',
          'product_nutrients',
          'products_fts',
          'product_summary_v',
          'catalog_metadata',
        ]) {
          if (!tables.contains(req)) {
            throw CatalogUpdateException(
              'missing_table',
              'Catalog missing required table/view: $req',
            );
          }
        }
      } finally {
        db.dispose();
      }
    } catch (e) {
      if (stagingFile.existsSync()) {
        await stagingFile.delete();
      }
      rethrow;
    }

    // 6. Atomic swap with rollback protection
    liveDataSource?.close();
    final hadPrevious = targetFile.existsSync();
    if (hadPrevious) {
      if (backupFile.existsSync()) await backupFile.delete();
      await targetFile.rename(backupFile.path);
    }

    try {
      await stagingFile.rename(targetFile.path);
      liveDataSource?.reloadAtPath(targetFile.path);
      if (backupFile.existsSync()) {
        await backupFile.delete();
      }
    } catch (_) {
      // Automatic rollback to previous known-good catalog
      if (backupFile.existsSync()) {
        if (targetFile.existsSync()) await targetFile.delete();
        await backupFile.rename(targetFile.path);
        liveDataSource?.reloadAtPath(targetFile.path);
      }
      rethrow;
    }
  }
}
