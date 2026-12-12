// SPDX-License-Identifier: Apache-2.0
package org.lya.trustedcore.probe;

import android.app.Activity;
import android.app.Instrumentation;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyInfo;
import android.security.keystore.KeyProperties;
import android.security.keystore.KeyProtection;
import android.security.keystore.UserNotAuthenticatedException;
import android.util.AtomicFile;

import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Arrays;
import java.util.Date;
import java.util.UUID;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.Mac;
import javax.crypto.SecretKey;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.GCMParameterSpec;

/** Checks hardware-backed AES import and key use across reboot. */
public final class KeystoreCheck extends Instrumentation {
    private static final String PROVIDER = "AndroidKeyStore";
    private static final String REGULAR = "lya_keystore_regular";
    private static final String CREDENTIAL = "lya_keystore_credential";
    private static final String TRANSFORMATION = "AES/GCM/NoPadding";
    private static final int CREDENTIAL_TIMEOUT_SECONDS = 30;
    private static final int GCM_IV_BYTES = 12;
    private static final int GCM_TAG_BITS = 128;
    private static final byte[] MESSAGE = "LYA TrustedCore reboot check".getBytes(StandardCharsets.UTF_8);
    // Keymaster 3.0 types.hal wire tags and enum values used by the Pie control.
    private static final int KM_TAG_ALGORITHM = 0x10000002;
    private static final int KM_TAG_PURPOSE = 0x20000001;
    private static final int KM_TAG_KEY_SIZE = 0x30000003;
    private static final int KM_TAG_BLOCK_MODE = 0x20000004;
    private static final int KM_TAG_DIGEST = 0x20000005;
    private static final int KM_TAG_PADDING = 0x20000006;
    private static final int KM_TAG_MIN_MAC_LENGTH = 0x30000008;
    private static final int KM_TAG_NO_AUTH_REQUIRED = 0x700001f7;
    private static final int KM_TAG_CREATION_DATETIME = 0x600002bd;
    private static final int KM_ALGORITHM_AES = 32;
    private static final int KM_ALGORITHM_HMAC = 128;
    private static final int KM_PURPOSE_DECRYPT = 1;
    private static final int KM_PURPOSE_SIGN = 2;
    private static final int KM_PURPOSE_VERIFY = 3;
    private static final int KM_DIGEST_SHA_2_256 = 4;
    private static final int KM_MODE_GCM = 32;
    private static final int KM_PAD_NONE = 1;
    private static final int KM_KEY_FORMAT_RAW = 3;
    private static final int KEYSTORE_NO_ERROR = 1;

    private String mode;

    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        mode = arguments.getString("mode", "check");
        start();
    }

    @Override public void onStart() {
        var result = new Bundle();
        try {
            runCheck(result);
            result.putString("verified_mode", mode);
            finish(Activity.RESULT_OK, result);
        } catch (Exception error) {
            result.putString("failure", error.toString());
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private void runCheck(Bundle result) throws Exception {
        var store = KeyStore.getInstance(PROVIDER);
        store.load(null);
        result.putString("build_fingerprint", Build.FINGERPRINT);
        if (mode.equals("import-control")) {
            checkAesPaths(store, result);
            return;
        }
        if (mode.equals("pie-import-order")) {
            if (getTargetContext().getApplicationInfo().targetSdkVersion != 27) {
                throw new IllegalStateException("Build the probe with --pie-import-order");
            }
            checkPieImportOrder(store, result);
            return;
        }

        var context = getTargetContext();
        var file = new AtomicFile(new File(context.getFilesDir(), "reboot-check"));
        int boot = Settings.Global.getInt(context.getContentResolver(), Settings.Global.BOOT_COUNT);
        result.putInt("boot_count", boot);

        switch (mode) {
            case "check":
                String alias = REGULAR + "_check";
                try {
                    SecretKey key = generate(alias, false);
                    requireHardware(key, false, result);
                    decrypt(key, encrypt(key));
                } finally {
                    store.deleteEntry(alias);
                }
                break;
            case "provision":
                requireReleaseBuild();
                if (file.getBaseFile().exists() || store.containsAlias(REGULAR)
                        || store.containsAlias(CREDENTIAL)) {
                    throw new IllegalStateException("A reboot check is already provisioned");
                }
                try {
                    SecretKey key = generate(REGULAR, false);
                    SecretKey credential = generate(CREDENTIAL, true);
                    requireHardware(key, false, result);
                    requireHardware(credential, true, result);
                    save(file, boot, encrypt(key), encrypt(credential));
                } catch (Exception error) {
                    cleanup(store, file);
                    throw error;
                }
                break;
            case "verify-expired":
            case "verify-unlocked":
                requireReleaseBuild();
                try (var record = new DataInputStream(file.openRead())) {
                    int originalBoot = record.readInt();
                    result.putInt("provisioned_boot_count", originalBoot);
                    if (originalBoot >= boot || !Build.FINGERPRINT.equals(record.readUTF())) {
                        throw new IllegalStateException("Expected a later boot of the provisioned firmware");
                    }
                    SecretKey key = (SecretKey) store.getKey(REGULAR, null);
                    SecretKey credential = (SecretKey) store.getKey(CREDENTIAL, null);
                    requireHardware(key, false, result);
                    requireHardware(credential, true, result);
                    decrypt(key, readCiphertext(record));
                    byte[] encrypted = readCiphertext(record);
                    if (mode.equals("verify-expired")) {
                        try {
                            decrypt(credential, encrypted);
                        } catch (UserNotAuthenticatedException expected) {
                            result.putBoolean("expired_credential_rejected", true);
                            return;
                        }
                        throw new IllegalStateException("The credential key accepted an expired authorization");
                    }
                    decrypt(credential, encrypted);
                }
                break;
            case "cleanup":
                cleanup(store, file);
                break;
            default:
                throw new IllegalArgumentException("Unknown mode " + mode);
        }
    }

    private static void requireReleaseBuild() {
        if (Build.VERSION.SDK_INT < 35 || !"user".equals(Build.TYPE)
                || !"release-keys".equals(Build.TAGS)) {
            throw new IllegalStateException("Expected a release-signed user build on API 35 or newer");
        }
    }

    private static void checkAesPaths(KeyStore store, Bundle result) throws Exception {
        int bothPurposes = KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT;
        checkAesPath(store, result, "generated_aes256_gcm", bothPurposes, 256, false);
        checkAesPath(store, result, "imported_decrypt_only_aes128_gcm",
                KeyProperties.PURPOSE_DECRYPT, 128, true);
        checkAesPath(store, result, "imported_decrypt_only_aes256_gcm",
                KeyProperties.PURPOSE_DECRYPT, 256, true);
        checkAesPath(store, result, "imported_encrypt_decrypt_aes256_gcm", bothPurposes, 256, true);
    }

    private static void checkPieImportOrder(KeyStore store, Bundle result) throws Exception {
        if (Build.VERSION.SDK_INT != 28) {
            throw new IllegalStateException("Expected the Android 9 Keystore service");
        }
        // Use the ordinary Pie Keystore framework path and the probe's own aliases.
        var legacy = Class.forName("android.security.KeyStore");
        var argsType = Class.forName("android.security.keymaster.KeymasterArguments");
        var characteristics = Class.forName("android.security.keymaster.KeyCharacteristics");
        var keystore = legacy.getMethod("getInstance").invoke(null);
        var newArgs = argsType.getConstructor();
        var newCharacteristics = characteristics.getConstructor();
        var addEnum = argsType.getMethod("addEnum", int.class, int.class);
        var addUnsignedInt = argsType.getMethod("addUnsignedInt", int.class, long.class);
        var addBoolean = argsType.getMethod("addBoolean", int.class);
        var addDate = argsType.getMethod("addDate", int.class, Date.class);
        var importKey = legacy.getMethod("importKey", String.class, argsType, int.class,
                byte[].class, int.class, characteristics);

        var generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES);
        generator.init(256);
        SecretKey key = generator.generateKey();
        byte[] ciphertext = encrypt(key);
        byte[] raw = key.getEncoded();
        try {
            for (String name : new String[] {"android_9_order", "android_17_order",
                    "android_17_order_with_creation_datetime"}) {
                boolean minMacFirst = !name.equals("android_9_order");
                String alias = "lya_keystore_order_" + UUID.randomUUID();
                var args = newArgs.newInstance();
                addEnum.invoke(args, KM_TAG_ALGORITHM, KM_ALGORITHM_AES);
                addEnum.invoke(args, KM_TAG_PURPOSE, KM_PURPOSE_DECRYPT);
                if (minMacFirst) {
                    addUnsignedInt.invoke(args, KM_TAG_MIN_MAC_LENGTH, 96L);
                }
                addEnum.invoke(args, KM_TAG_BLOCK_MODE, KM_MODE_GCM);
                addEnum.invoke(args, KM_TAG_PADDING, KM_PAD_NONE);
                addBoolean.invoke(args, KM_TAG_NO_AUTH_REQUIRED);
                if (!minMacFirst) {
                    addUnsignedInt.invoke(args, KM_TAG_MIN_MAC_LENGTH, 96L);
                }
                if (name.equals("android_17_order_with_creation_datetime")) {
                    addDate.invoke(args, KM_TAG_CREATION_DATETIME, new Date());
                }
                try {
                    int status = (int) importKey.invoke(keystore, "USRPKEY_" + alias, args,
                            KM_KEY_FORMAT_RAW, raw, 0, newCharacteristics.newInstance());
                    result.putInt(name + "_status", status);
                    if (status == KEYSTORE_NO_ERROR) {
                        SecretKey imported = (SecretKey) store.getKey(alias, null);
                        var info = requireHardware(imported, false, new Bundle());
                        if (info.getKeySize() != 256
                                || info.getPurposes() != KeyProperties.PURPOSE_DECRYPT) {
                            throw new IllegalStateException("Expected a decrypt-only AES-256 key");
                        }
                        decrypt(imported, ciphertext);
                        result.putString(name, "hardware-backed round trip passed");
                    }
                } catch (Exception error) {
                    result.putString(name, error.toString());
                } finally {
                    store.deleteEntry(alias);
                }
            }
        } finally {
            Arrays.fill(raw, (byte) 0);
        }

        var generateKey = legacy.getMethod("generateKey", String.class, argsType, byte[].class,
                int.class, characteristics);
        for (boolean includeTimestamp : new boolean[] {false, true}) {
            String name = includeTimestamp
                    ? "hmac_with_creation_datetime" : "hmac_without_creation_datetime";
            String alias = "lya_keystore_hmac_" + UUID.randomUUID();
            var args = newArgs.newInstance();
            addEnum.invoke(args, KM_TAG_ALGORITHM, KM_ALGORITHM_HMAC);
            addUnsignedInt.invoke(args, KM_TAG_KEY_SIZE, 256L);
            addUnsignedInt.invoke(args, KM_TAG_MIN_MAC_LENGTH, 256L);
            addEnum.invoke(args, KM_TAG_DIGEST, KM_DIGEST_SHA_2_256);
            addEnum.invoke(args, KM_TAG_PURPOSE, KM_PURPOSE_SIGN);
            addEnum.invoke(args, KM_TAG_PURPOSE, KM_PURPOSE_VERIFY);
            addBoolean.invoke(args, KM_TAG_NO_AUTH_REQUIRED);
            if (includeTimestamp) {
                addDate.invoke(args, KM_TAG_CREATION_DATETIME, new Date());
            }
            try {
                int status = (int) generateKey.invoke(keystore, "USRPKEY_" + alias, args,
                        new byte[0], 0, newCharacteristics.newInstance());
                result.putInt(name + "_status", status);
                if (status == KEYSTORE_NO_ERROR) {
                    SecretKey generated = (SecretKey) store.getKey(alias, null);
                    var info = requireHardware(generated, false, new Bundle());
                    var mac = Mac.getInstance("HmacSHA256");
                    mac.init(generated);
                    if (info.getKeySize() != 256 || mac.doFinal(MESSAGE).length != 32) {
                        throw new IllegalStateException("Expected a usable hardware HMAC-SHA256 key");
                    }
                    result.putString(name, "hardware-backed HMAC passed");
                }
            } catch (Exception error) {
                result.putString(name, error.toString());
            } finally {
                store.deleteEntry(alias);
            }
        }
    }

    private static void checkAesPath(KeyStore store, Bundle result, String name, int purposes,
                                     int keySize, boolean importKey) throws Exception {
        String alias = "lya_keystore_control_" + UUID.randomUUID();
        try {
            SecretKey encryptionKey;
            if (importKey) {
                var generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES);
                generator.init(keySize);
                encryptionKey = generator.generateKey();
                var protection = new KeyProtection.Builder(purposes)
                        .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                        .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                        .build();
                store.setEntry(alias, new KeyStore.SecretKeyEntry(encryptionKey), protection);
            } else {
                encryptionKey = generate(alias, false);
            }
            SecretKey decryptionKey = (SecretKey) store.getKey(alias, null);
            var authorization = new Bundle();
            requireHardware(decryptionKey, false, authorization);
            result.putBundle(name + "_authorization", authorization);
            decrypt(decryptionKey, encrypt(encryptionKey));
            result.putString(name, "hardware-backed round trip passed");
        } catch (Exception error) {
            // Report each result independently, including failure in the legacy HAL.
            result.putString(name, error.toString());
            if (error.getCause() != null) {
                result.putString(name + "_cause", error.getCause().toString());
            }
        } finally {
            store.deleteEntry(alias);
        }
    }

    private static SecretKey generate(String alias, boolean credential) throws Exception {
        var spec = new KeyGenParameterSpec.Builder(alias,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(256)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE);
        if (credential) {
            spec.setUserAuthenticationRequired(true).setUserAuthenticationParameters(
                    CREDENTIAL_TIMEOUT_SECONDS, KeyProperties.AUTH_DEVICE_CREDENTIAL);
        }
        var generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, PROVIDER);
        generator.init(spec.build());
        return generator.generateKey();
    }

    private static KeyInfo requireHardware(SecretKey key, boolean credential, Bundle result)
            throws Exception {
        if (key == null) {
            throw new IllegalStateException("The provisioned key is missing");
        }
        var factory = SecretKeyFactory.getInstance(key.getAlgorithm(), PROVIDER);
        var info = (KeyInfo) factory.getKeySpec(key, KeyInfo.class);
        if (Build.VERSION.SDK_INT < 31) {
            boolean secureHardware = info.isInsideSecureHardware();
            result.putBoolean("inside_secure_hardware", secureHardware);
            if (!secureHardware || info.isUserAuthenticationRequired() != credential) {
                throw new IllegalStateException("Expected a hardware-backed AES key");
            }
            return info;
        }
        result.putInt(credential ? "credential_security_level" : "aes_security_level",
                info.getSecurityLevel());
        if (credential) {
            result.putBoolean("credential_hardware_enforced",
                    info.isUserAuthenticationRequirementEnforcedBySecureHardware());
        }
        if (info.getSecurityLevel() != KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT
                || info.isUserAuthenticationRequired() != credential
                || (credential && !info.isUserAuthenticationRequirementEnforcedBySecureHardware())) {
            throw new IllegalStateException("Expected TrustedCore hardware enforcement");
        }
        return info;
    }

    private static byte[] encrypt(SecretKey key) throws Exception {
        var cipher = Cipher.getInstance(TRANSFORMATION);
        cipher.init(Cipher.ENCRYPT_MODE, key);
        byte[] iv = cipher.getIV();
        if (iv.length != GCM_IV_BYTES) {
            throw new IllegalStateException("Unexpected AES-GCM IV size");
        }
        byte[] encrypted = cipher.doFinal(MESSAGE);
        byte[] record = Arrays.copyOf(iv, GCM_IV_BYTES + encrypted.length);
        System.arraycopy(encrypted, 0, record, GCM_IV_BYTES, encrypted.length);
        return record;
    }

    private static void decrypt(SecretKey key, byte[] record) throws Exception {
        var cipher = Cipher.getInstance(TRANSFORMATION);
        cipher.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(GCM_TAG_BITS, record, 0, GCM_IV_BYTES));
        if (!Arrays.equals(MESSAGE, cipher.doFinal(record, GCM_IV_BYTES, record.length - GCM_IV_BYTES))) {
            throw new IllegalStateException("The preserved ciphertext decrypted to different bytes");
        }
    }

    private static byte[] readCiphertext(DataInputStream record) throws Exception {
        byte[] ciphertext = new byte[GCM_IV_BYTES + MESSAGE.length + GCM_TAG_BITS / 8];
        record.readFully(ciphertext);
        return ciphertext;
    }

    private static void save(AtomicFile file, int boot, byte[] regular, byte[] credential) throws Exception {
        FileOutputStream output = file.startWrite();
        try {
            var record = new DataOutputStream(output);
            record.writeInt(boot);
            record.writeUTF(Build.FINGERPRINT);
            record.write(regular);
            record.write(credential);
            record.flush();
            file.finishWrite(output);
        } catch (Exception error) {
            file.failWrite(output);
            throw error;
        }
    }

    private static void cleanup(KeyStore store, AtomicFile file) throws Exception {
        store.deleteEntry(REGULAR);
        store.deleteEntry(CREDENTIAL);
        file.delete();
    }
}
