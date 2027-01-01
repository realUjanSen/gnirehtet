package com.genymobile.gnirehtet;

import android.app.Activity;
import android.content.pm.PackageManager;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Launcher screen so the app shows up in the app drawer and can be uninstalled normally.
 * It does not start tethering itself; the Windows app does that over ADB.
 */
public class HelperInfoActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        int pad = (int) (24 * getResources().getDisplayMetrics().density);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setGravity(Gravity.CENTER_HORIZONTAL);
        layout.setPadding(pad, pad, pad, pad);

        TextView text = new TextView(this);
        text.setText(R.string.helper_info);
        text.setTextSize(16);
        text.setGravity(Gravity.CENTER_HORIZONTAL);
        layout.addView(text);

        Button uninstall = new Button(this);
        uninstall.setText(R.string.uninstall_helper);
        uninstall.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                Intent intent = new Intent(Intent.ACTION_DELETE, Uri.parse("package:" + getPackageName()));
                startActivity(intent);
            }
        });
        layout.addView(uninstall);

        setContentView(layout);

        // Android 13+ needs this permission before notifications are shown.
        // Denying it does not stop tethering; the foreground notification just stays hidden.
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(NOTIFICATION_PERMISSION) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[] {NOTIFICATION_PERMISSION}, 1);
        }
    }

    private static final String NOTIFICATION_PERMISSION = "android.permission.POST_NOTIFICATIONS";
}
