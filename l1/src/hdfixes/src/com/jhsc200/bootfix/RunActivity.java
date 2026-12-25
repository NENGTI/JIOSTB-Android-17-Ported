package com.jhsc200.bootfix;

import android.app.Activity;
import android.os.Bundle;
import android.widget.Toast;

/** Launcher entry: re-applies the fixes by hand (also takes the app out of the stopped state so boot broadcasts reach it). */
public class RunActivity extends Activity {
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        Toast.makeText(this, "Applying HD fixes…", Toast.LENGTH_SHORT).show();
        Fix.runAsync();
        finish();
    }
}
