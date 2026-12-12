import com.android.apksig.ApkVerifier;
import com.android.apksig.SigningCertificateLineage;
import java.io.File;
import java.security.cert.X509Certificate;
public class CheckLineagePair {
  public static void main(String[] args) throws Exception {
    ApkVerifier.Result a = new ApkVerifier.Builder(new File(args[0])).setMinCheckedPlatformVersion(37).setMaxCheckedPlatformVersion(37).build().verify();
    ApkVerifier.Result b = new ApkVerifier.Builder(new File(args[1])).setMinCheckedPlatformVersion(37).setMaxCheckedPlatformVersion(37).build().verify();
    if (!a.isVerified() || !b.isVerified()) throw new Exception("Invalid signature");
    SigningCertificateLineage x = a.getSigningCertificateLineage(), y = b.getSigningCertificateLineage();
    X509Certificate gsf = b.getSignerCertificates().get(0);
    System.out.println("{\"update_compatibility_gsf_to_gms\":" + SigningCertificateLineage.checkLineagesCompatibility(y, x) + ",\"reverse_update_compatibility_without_rollback\":" + SigningCertificateLineage.checkLineagesCompatibility(x, y) + ",\"gsf_current_signer_in_gms_lineage\":" + x.isCertificateInLineage(gsf) + ",\"gsf_signer_has_shared_uid_in_gms_lineage\":" + x.getSignerCapabilities(gsf).hasSharedUid() + ",\"gsf_signer_has_permission_in_gms_lineage\":" + x.getSignerCapabilities(gsf).hasPermission() + "}");
  }
}
