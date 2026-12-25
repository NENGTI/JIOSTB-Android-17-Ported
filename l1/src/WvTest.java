// Headless Widevine secure-decode test for the JHSC200 (run as root with app_process; no app install, no account).
// Usage: CLASSPATH=wvtest.jar app_process / WvTest <encrypted fragmented mp4 file> <license url> [frames]
// Prints the decoder used, whether the licence demands a secure decoder, and how many frames reached the surface.
import android.graphics.ImageFormat;
import android.hardware.HardwareBuffer;
import android.media.*;
import android.os.Looper;
import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.*;

public class WvTest {
    static final UUID WV = new UUID(0xEDEF8BA979D64ACEL, 0xA3C827DCD51D21EDL);

    static byte[] post(String url, byte[] body) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setDoOutput(true); c.setRequestMethod("POST"); c.setRequestProperty("Content-Type", "application/octet-stream");
        c.setConnectTimeout(15000); c.setReadTimeout(15000);
        c.getOutputStream().write(body);
        int code = c.getResponseCode();
        InputStream in = code < 400 ? c.getInputStream() : c.getErrorStream();
        ByteArrayOutputStream bo = new ByteArrayOutputStream(); byte[] b = new byte[8192]; int n;
        while (in != null && (n = in.read(b)) > 0) bo.write(b, 0, n);
        if (code >= 400) throw new IOException("licence HTTP " + code + ": " + bo.toString());
        return bo.toByteArray();
    }

    static byte[] psshBox(byte[] data) {
        ByteArrayOutputStream bo = new ByteArrayOutputStream(); DataOutputStream d = new DataOutputStream(bo);
        try { d.writeInt(32 + data.length); d.writeBytes("pssh"); d.writeInt(0);
              d.writeLong(WV.getMostSignificantBits()); d.writeLong(WV.getLeastSignificantBits());
              d.writeInt(data.length); d.write(data); } catch (IOException e) { throw new RuntimeException(e); }
        return bo.toByteArray();
    }

    public static void main(String[] a) throws Exception {
        Looper.prepare();
        // MediaDrm needs a package name: become a minimal system process ("android").
        Class.forName("android.app.ActivityThread").getMethod("systemMain").invoke(null);
        String file = a[0], lic = a[1]; int want = a.length > 2 ? Integer.parseInt(a[2]) : 120;
        MediaExtractor ex = new MediaExtractor(); ex.setDataSource(file);
        int track = -1; MediaFormat fmt = null;
        for (int i = 0; i < ex.getTrackCount(); i++) { MediaFormat f = ex.getTrackFormat(i);
            if (f.getString(MediaFormat.KEY_MIME).startsWith("video/")) { track = i; fmt = f; break; } }
        String mime = fmt.getString(MediaFormat.KEY_MIME);
        int w = fmt.getInteger(MediaFormat.KEY_WIDTH), h = fmt.getInteger(MediaFormat.KEY_HEIGHT);
        System.out.println("track " + mime + " " + w + "x" + h);
        ex.selectTrack(track);
        Map<UUID, byte[]> ps = ex.getPsshInfo();
        boolean clear = ps == null || !ps.containsKey(WV);   // clear file: no DRM, normal decoder (harness check)
        MediaDrm drm = null; byte[] sid = null; MediaCrypto crypto = null; boolean secure = false;
        if (!clear) {

        drm = new MediaDrm(WV);
        System.out.println("securityLevel " + drm.getPropertyString("securityLevel") + ", oemcrypto " + drm.getPropertyString("version")
            + ", hdcp " + hdcp(drm));
        try { sid = drm.openSession(); } catch (NotProvisionedException e) {
            MediaDrm.ProvisionRequest pr = drm.getProvisionRequest();
            String u = pr.getDefaultUrl() + "&signedRequest=" + new String(pr.getData());
            drm.provideProvisionResponse(post(u, new byte[0]));
            System.out.println("device certificate provisioned");
            sid = drm.openSession(); }
        MediaDrm.KeyRequest kr = drm.getKeyRequest(sid, psshBox(ps.get(WV)), "video/mp4", MediaDrm.KEY_TYPE_STREAMING, null);
        drm.provideKeyResponse(sid, post(lic, kr.getData()));
        System.out.println("licence OK, keys: " + drm.queryKeyStatus(sid));
        crypto = new MediaCrypto(WV, sid);
        secure = crypto.requiresSecureDecoderComponent(mime);
        }
        System.out.println("requiresSecureDecoder " + secure);

        fmt.setFeatureEnabled(MediaCodecInfo.CodecCapabilities.FEATURE_SecurePlayback, secure);
        String name = new MediaCodecList(MediaCodecList.ALL_CODECS).findDecoderForFormat(fmt);
        if (name == null) { fmt.setFeatureEnabled(MediaCodecInfo.CodecCapabilities.FEATURE_SecurePlayback, false);
            name = new MediaCodecList(MediaCodecList.ALL_CODECS).findDecoderForFormat(fmt); if (secure) name += ".secure"; }
        System.out.println("decoder " + name);

        boolean prot = secure || "1".equals(System.getenv("WV_PROTECTED"));   // WV_PROTECTED=1: protected output buffers even for clear
        long usage = HardwareBuffer.USAGE_GPU_SAMPLED_IMAGE | (prot ? HardwareBuffer.USAGE_PROTECTED_CONTENT : 0);
        String mi = System.getenv("WV_MAXIMAGES"); int maxImages = mi != null ? Integer.parseInt(mi) : 2;  // OMX (11.4.5) needs 2, Codec2 more
        System.out.println("ImageReader maxImages " + maxImages);
        ImageReader ir = ImageReader.newInstance(w, h, ImageFormat.PRIVATE, maxImages, usage);
        MediaCodec mc = MediaCodec.createByCodecName(name);
        mc.configure(fmt, ir.getSurface(), crypto, 0);
        mc.start();
        MediaCodec.BufferInfo bi = new MediaCodec.BufferInfo(); MediaCodec.CryptoInfo ci = new MediaCodec.CryptoInfo();
        int in = 0, out = 0, images = 0, encrypted = 0; boolean eos = false; long t0 = System.currentTimeMillis();
        String err = null; String ea = System.getenv("WV_EOS_AFTER"); int eosAfter = ea != null ? Integer.parseInt(ea) : 0;
        try {
            while (out < want && System.currentTimeMillis() - t0 < 60000) {
                if (!eos) { int ix = mc.dequeueInputBuffer(10000);
                    if (ix >= 0) { int n = ex.readSampleData(mc.getInputBuffer(ix), 0);
                        if (eosAfter > 0 && in >= eosAfter) n = -1;   // WV_EOS_AFTER=N: end of stream after N samples
                        if (n < 0) { mc.queueInputBuffer(ix, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM); eos = true; }
                        else { if ((ex.getSampleFlags() & MediaExtractor.SAMPLE_FLAG_ENCRYPTED) != 0) {
                                   ex.getSampleCryptoInfo(ci); mc.queueSecureInputBuffer(ix, 0, ci, ex.getSampleTime(), 0); encrypted++; }
                               else mc.queueInputBuffer(ix, 0, n, ex.getSampleTime(), 0);
                               in++; ex.advance(); } } }
                int ox = mc.dequeueOutputBuffer(bi, 10000);
                if (ox >= 0) { mc.releaseOutputBuffer(ox, true); out++; if ((bi.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) break; }
                else if (ox == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) System.out.println("output format " + mc.getOutputFormat());
                Image im; while ((im = ir.acquireNextImage()) != null) { images++; im.close(); }
            }
        } catch (MediaCodec.CryptoException e) { err = "CryptoException code " + e.getErrorCode() + ": " + e.getMessage();
        } catch (Exception e) { err = e.toString(); }
        Thread.sleep(300); Image im; while ((im = ir.acquireNextImage()) != null) { images++; im.close(); }
        System.out.println("queued " + in + " (" + encrypted + " encrypted), decoded " + out + ", frames on surface " + images
            + ", " + (System.currentTimeMillis() - t0) + " ms" + (err != null ? ", ERROR " + err : ""));
        System.out.println(err == null && out >= Math.min(want, 30) && images > 0 ? "RESULT PASS" : "RESULT FAIL");
        try { mc.stop(); } catch (Exception e) {} mc.release(); if (crypto != null) { crypto.release(); drm.closeSession(sid); drm.close(); }
        System.exit(0);
    }

    static String hdcp(MediaDrm d) { try { return d.getConnectedHdcpLevel() + "/" + d.getMaxHdcpLevel(); } catch (Throwable t) { return "?"; } }
}
