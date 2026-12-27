import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:opennutritracker/core/utils/encrypted_backup_codec.dart';

void main() {
  group('EncryptedBackupCodec (AES-256-GCM + PBKDF2)', () {
    test('round-trips archive bytes cleanly with valid password', () async {
      final sampleZip = Uint8List.fromList(
        utf8.encode('{"user":"Олексій","diary":[{"kcal":1950}]}'),
      );

      final encrypted = await EncryptedBackupCodec.encryptBytes(
        sampleZip,
        'StrongPassphrase!2026',
        iterations: 10000, // Fast in unit tests while testing real PBKDF2
      );

      expect(EncryptedBackupCodec.isEncryptedBackup(encrypted), isTrue);
      expect(encrypted.length, greaterThan(sampleZip.length));

      final decrypted = await EncryptedBackupCodec.decryptBytes(
        encrypted,
        'StrongPassphrase!2026',
      );
      expect(decrypted, equals(sampleZip));
    });

    test('rejects wrong password with EncryptedBackupException', () async {
      final sample = Uint8List.fromList(utf8.encode('secret diary'));
      final encrypted = await EncryptedBackupCodec.encryptBytes(
        sample,
        'correct-password',
        iterations: 10000,
      );

      await expectLater(
        () => EncryptedBackupCodec.decryptBytes(encrypted, 'wrong-password'),
        throwsA(isA<EncryptedBackupException>()),
      );
    });

    test('rejects tampered ciphertext (GCM authentication)', () async {
      final sample = Uint8List.fromList(utf8.encode('secret diary payload'));
      final encrypted = await EncryptedBackupCodec.encryptBytes(
        sample,
        'my-password',
        iterations: 10000,
      );

      final tampered = Uint8List.fromList(encrypted);
      tampered[EncryptedBackupCodec.headerLength] ^= 0xFF;

      await expectLater(
        () => EncryptedBackupCodec.decryptBytes(tampered, 'my-password'),
        throwsA(isA<EncryptedBackupException>()),
      );
    });

    test('detects non-encrypted zip bytes accurately', () {
      final plainZip = Uint8List.fromList([0x50, 0x4B, 0x03, 0x04, 0x14, 0x00]);
      expect(EncryptedBackupCodec.isEncryptedBackup(plainZip), isFalse);
    });
  });
}
