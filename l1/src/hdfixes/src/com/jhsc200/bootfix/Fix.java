package com.jhsc200.bootfix;

import android.util.Log;
import java.io.*;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;

/** Runs /data/local/jhs17/apply.sh (or the script of the older manual setup) as root through the box's own adbd on 127.0.0.1:5555
 *  (r20 userdebug: adbd listens on TCP without auth, ro.adb.secure=0). The script runs detached, logging to boot.log. */
final class Fix {
    static final String TAG = "jhsc200-bootfix";
    /* Synchronous on purpose: a child detached with setsid still died when this connection closed. */
    static final String CMD = "shell,raw:F=%d; S=/data/local/jhs17/apply.sh; [ -f $S ] || S=/data/local/jhsc200/apply_jhsc200_fixes.sh; L=${S%%/*}/boot.log; if [ -f $S ]; then "
        + "{ echo \"=== $(date) boot apply\"; FORCE=$F sh $S; echo \"=== exit $?\"; } > $L 2>&1; tail -3 $L; "
        + "else echo missing; fi";

    private static final int CNXN = 0x4e584e43, OPEN = 0x4e45504f, OKAY = 0x59414b4f, WRTE = 0x45545257, CLSE = 0x45534c43;

    static void runAsync() { new Thread(() -> run(true), "bootfix").start(); }

    static String run(boolean force) {
        String out = "";
        for (int attempt = 0; attempt < 20; attempt++) {          // adbd may still be starting, or restarting for root:
            try {
                String r = exec("root:");
                if (r.contains("restarting")) { Thread.sleep(3000); continue; }
                out = exec(String.format(java.util.Locale.ROOT, CMD, force ? 1 : 0));
                Log.i(TAG, "root: " + r.trim() + " | " + out.trim());
                return out;
            } catch (Exception e) {
                Log.w(TAG, "attempt " + attempt + ": " + e);
                try { Thread.sleep(3000); } catch (InterruptedException ie) { return "interrupted"; }
            }
        }
        Log.e(TAG, "gave up");
        return "failed";
    }

    private static String exec(String service) throws IOException {
        try (Socket s = new Socket("127.0.0.1", 5555)) {
            s.setSoTimeout(90000);
            DataInputStream in = new DataInputStream(new BufferedInputStream(s.getInputStream()));
            OutputStream o = s.getOutputStream();
            send(o, CNXN, 0x01000000, 256 * 1024, "host::\0".getBytes(StandardCharsets.UTF_8));
            int[] h = new int[6]; byte[] p = read(in, h);
            if (h[0] != CNXN) throw new IOException("no CNXN (auth on?) got " + Integer.toHexString(h[0]));
            send(o, OPEN, 1, 0, (service + "\0").getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            while (true) {
                try { p = read(in, h); } catch (EOFException e) { break; }
                if (h[0] == WRTE) { sb.append(new String(p, StandardCharsets.UTF_8)); send(o, OKAY, 1, h[1], new byte[0]); }
                else if (h[0] == CLSE) break;
            }
            return sb.toString();
        }
    }

    private static void send(OutputStream o, int cmd, int a0, int a1, byte[] data) throws IOException {
        int sum = 0; for (byte b : data) sum += b & 0xff;
        ByteBuffer b = ByteBuffer.allocate(24 + data.length).order(ByteOrder.LITTLE_ENDIAN);
        b.putInt(cmd).putInt(a0).putInt(a1).putInt(data.length).putInt(sum).putInt(~cmd).put(data);
        o.write(b.array()); o.flush();
    }

    private static byte[] read(DataInputStream in, int[] h) throws IOException {
        byte[] hb = new byte[24]; in.readFully(hb);
        ByteBuffer b = ByteBuffer.wrap(hb).order(ByteOrder.LITTLE_ENDIAN);
        for (int i = 0; i < 6; i++) h[i] = b.getInt();
        byte[] p = new byte[h[3]]; in.readFully(p); return p;
    }
}
