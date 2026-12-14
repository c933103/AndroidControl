import java.io.ByteArrayInputStream;
import java.math.BigInteger;
import java.security.KeyPairGenerator;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.Arrays;
import java.util.Date;
import java.util.Locale;
import org.bouncycastle.asn1.x500.X500Name;
import org.bouncycastle.asn1.x509.SubjectPublicKeyInfo;
import org.bouncycastle.cert.X509v3CertificateBuilder;
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder;

class CertSmoke {
    public static void main(String[] args) throws Exception {
        var generator = KeyPairGenerator.getInstance("RSA");
        generator.initialize(2048);
        var ephemeral = generator.generateKeyPair();
        var subject = new X500Name("CN=00");
        var signer = new JcaContentSignerBuilder("SHA256withRSA").build(ephemeral.getPrivate());
        var cert = new X509v3CertificateBuilder(subject, BigInteger.ONE, new Date(0),
            new Date(2461449600000L), Locale.ROOT, subject,
            SubjectPublicKeyInfo.getInstance(ephemeral.getPublic().getEncoded())).build(signer);
        var parsed = (X509Certificate) CertificateFactory.getInstance("X.509")
            .generateCertificate(new ByteArrayInputStream(cert.getEncoded()));
        parsed.verify(ephemeral.getPublic());
        if (!Arrays.equals(ephemeral.getPublic().getEncoded(), parsed.getPublicKey().getEncoded()))
            throw new AssertionError("Unexpected public key");
        System.out.println("Self-signed certificate built, parsed and verified");
    }
}
