package com.lanyue.workbench;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import java.security.KeyStore;
import java.nio.charset.StandardCharsets;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.SecretKey;

public final class Vault {
    private static synchronized SecretKey key() throws Exception {
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
        String alias="lanyue-secondary-aes-v1";
        if(!ks.containsAlias(alias)){
            KeyGenerator gen=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
            gen.init(new KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build());
            gen.generateKey();
        }
        return (SecretKey)ks.getKey(alias,null);
    }
    public static byte[] encrypt(byte[] raw,String profile) throws Exception {
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.ENCRYPT_MODE,key());c.updateAAD(profile.getBytes(StandardCharsets.UTF_8));
        byte[] iv=c.getIV(),cipher=c.doFinal(raw);
        byte[] out=new byte[1+iv.length+cipher.length];out[0]=(byte)iv.length;System.arraycopy(iv,0,out,1,iv.length);System.arraycopy(cipher,0,out,1+iv.length,cipher.length);return out;
    }
    public static byte[] decrypt(byte[] raw,String profile) throws Exception {
        int n=raw.length>0?raw[0]&255:0;if(n!=12||raw.length<=n+17)throw new SecurityException("invalid vault");
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,raw,1,n));c.updateAAD(profile.getBytes(StandardCharsets.UTF_8));
        return c.doFinal(raw,1+n,raw.length-1-n);
    }
}
