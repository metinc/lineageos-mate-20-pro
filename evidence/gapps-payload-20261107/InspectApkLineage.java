import com.android.apksig.ApkVerifier;
import com.android.apksig.SigningCertificateLineage;
import java.io.File;
import java.security.MessageDigest;
import java.security.cert.X509Certificate;
import java.util.HexFormat;
import java.util.ArrayList;
import java.util.List;

public class InspectApkLineage {
  static String q(String s) { return "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\""; }
  static String hash(X509Certificate c) throws Exception { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(c.getEncoded())); }
  public static void main(String[] args) throws Exception {
    for (String file : args) {
      ApkVerifier.Result r = new ApkVerifier.Builder(new File(file)).setMinCheckedPlatformVersion(37).setMaxCheckedPlatformVersion(37).build().verify();
      SigningCertificateLineage l = r.getSigningCertificateLineage();
      List<String> latest = new ArrayList<>();
      for (X509Certificate c : r.getSignerCertificates()) latest.add(q(hash(c)));
      List<String> lineage = new ArrayList<>();
      if (l != null) for (X509Certificate c : l.getCertificatesInLineage()) {
        SigningCertificateLineage.SignerCapabilities a = l.getSignerCapabilities(c);
        lineage.add("{\"sha256\":" + q(hash(c)) + ",\"shared_uid\":" + a.hasSharedUid() + ",\"installed_data\":" + a.hasInstalledData() + ",\"permission\":" + a.hasPermission() + ",\"rollback\":" + a.hasRollback() + ",\"auth\":" + a.hasAuth() + "}");
      }
      System.out.println("{\"apk\":" + q(file) + ",\"checked_sdk\":37,\"verified\":" + r.isVerified() + ",\"v3\":" + r.isVerifiedUsingV3Scheme() + ",\"errors\":" + q(r.getAllErrors().toString()) + ",\"signer_certificates\":[" + String.join(",", latest) + "],\"lineage\":[" + String.join(",", lineage) + "]}");
      if (!r.isVerified()) throw new Exception("APK signature verification failed");
    }
  }
}
