import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';

import 'package:cryptography/cryptography.dart';

class EncryptedBackupException implements Exception {
  final String message;
  const EncryptedBackupException(this.message);

  @override
  String toString() => 'EncryptedBackupException: $message';
}

/// Password-protected AES-256-GCM + PBKDF2-HMAC-SHA256 container for
/// OpenNutriTracker UA local backups (`.ontua.enc`).
///
/// Binary layout (big-endian):
/// - [0..6)   ASCII magic header: `ONTUA1`
/// - [6]      Format version: `0x01`
/// - [7..11)  PBKDF2 iteration count (`uint32`)
/// - [11..27) Random 16-byte salt
/// - [27..39) Random 12-byte AES-GCM nonce
/// - [39..N-16) AES-256-GCM ciphertext
/// - [N-16..N)  16-byte GCM authentication tag (MAC)
class EncryptedBackupCodec {
  static final List<int> _magic = utf8.encode('ONTUA1');
  static const int formatVersion = 1;
  static const int defaultIterations = 210000;
  static const int minIterations = 10000;
  static const int maxIterations = 2000000;
  static const int saltLength = 16;
  static const int nonceLength = 12;
  static const int macLength = 16;
  static const int headerLength = 6 + 1 + 4 + saltLength + nonceLength; // 39

  static bool isEncryptedBackup(Uint8List bytes) {
    if (bytes.length < headerLength + macLength) return false;
    for (var i = 0; i < _magic.length; i++) {
      if (bytes[i] != _magic[i]) return false;
    }
    return bytes[6] == formatVersion;
  }

  static Future<Uint8List> encryptBytes(
    Uint8List plainBytes,
    String password, {
    int iterations = defaultIterations,
  }) async {
    if (password.isEmpty) {
      throw const EncryptedBackupException('Password cannot be empty');
    }
    if (iterations < minIterations || iterations > maxIterations) {
      throw EncryptedBackupException(
        'Invalid PBKDF2 iterations: $iterations',
      );
    }

    final rng = Random.secure();
    final salt = Uint8List.fromList(
      List<int>.generate(saltLength, (_) => rng.nextInt(256)),
    );
    final nonce = Uint8List.fromList(
      List<int>.generate(nonceLength, (_) => rng.nextInt(256)),
    );

    final secretKey = await _deriveKey(password, salt, iterations);
    final header = _buildHeader(iterations, salt, nonce);

    final cipher = AesGcm.with256bits();
    final secretBox = await cipher.encrypt(
      plainBytes,
      secretKey: secretKey,
      nonce: nonce,
      aad: header,
    );

    final out = BytesBuilder(copy: false)
      ..add(header)
      ..add(secretBox.cipherText)
      ..add(secretBox.mac.bytes);
    return out.toBytes();
  }

  static Future<Uint8List> decryptBytes(
    Uint8List encryptedBytes,
    String password,
  ) async {
    if (password.isEmpty) {
      throw const EncryptedBackupException('Password cannot be empty');
    }
    if (!isEncryptedBackup(encryptedBytes)) {
      throw const EncryptedBackupException(
        'Not a valid OpenNutriTracker UA encrypted backup container',
      );
    }

    final headerView = ByteData.sublistView(encryptedBytes, 0, headerLength);
    final iterations = headerView.getUint32(7, Endian.big);
    if (iterations < minIterations || iterations > maxIterations) {
      throw EncryptedBackupException(
        'Unsupported PBKDF2 iteration count: $iterations',
      );
    }

    final salt = Uint8List.sublistView(encryptedBytes, 11, 11 + saltLength);
    final nonce = Uint8List.sublistView(
      encryptedBytes,
      11 + saltLength,
      headerLength,
    );
    final header = Uint8List.sublistView(encryptedBytes, 0, headerLength);

    final cipherTextEnd = encryptedBytes.length - macLength;
    final cipherText = Uint8List.sublistView(
      encryptedBytes,
      headerLength,
      cipherTextEnd,
    );
    final macBytes = Uint8List.sublistView(encryptedBytes, cipherTextEnd);

    final secretKey = await _deriveKey(password, salt, iterations);
    final cipher = AesGcm.with256bits();

    try {
      final clear = await cipher.decrypt(
        SecretBox(cipherText, nonce: nonce, mac: Mac(macBytes)),
        secretKey: secretKey,
        aad: header,
      );
      return Uint8List.fromList(clear);
    } on SecretBoxAuthenticationError {
      throw const EncryptedBackupException(
        'Wrong password or corrupted encrypted backup',
      );
    }
  }

  static Uint8List _buildHeader(
    int iterations,
    Uint8List salt,
    Uint8List nonce,
  ) {
    final header = Uint8List(headerLength);
    header.setRange(0, 6, _magic);
    header[6] = formatVersion;
    ByteData.sublistView(header).setUint32(7, iterations, Endian.big);
    header.setRange(11, 11 + saltLength, salt);
    header.setRange(11 + saltLength, headerLength, nonce);
    return header;
  }

  static Future<SecretKey> _deriveKey(
    String password,
    Uint8List salt,
    int iterations,
  ) {
    final pbkdf2 = Pbkdf2(
      macAlgorithm: Hmac.sha256(),
      iterations: iterations,
      bits: 256,
    );
    return pbkdf2.deriveKey(
      secretKey: SecretKey(utf8.encode(password)),
      nonce: salt,
    );
  }
}
