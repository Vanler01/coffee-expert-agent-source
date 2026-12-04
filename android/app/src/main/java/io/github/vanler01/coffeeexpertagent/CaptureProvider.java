package io.github.vanler01.coffeeexpertagent;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;

/**
 * ที่พักรูปจากกล้องชั่วคราว 1 ไฟล์ใน cache ของแอป (ไม่ลงแกลเลอรี ไม่ต้องขอสิทธิ์พื้นที่เก็บ)
 * แอปกล้องเขียนลง content://…capture/photo.jpg → WebView อ่านไปส่ง AI → ลบตอนถ่ายครั้งถัดไป/เปิดแอปใหม่
 */
public class CaptureProvider extends ContentProvider {
    static final String NAME = "photo.jpg";

    static Uri uri(android.content.Context c) {
        return Uri.parse("content://" + c.getPackageName() + ".capture/" + NAME);
    }

    static File file(android.content.Context c) {
        return new File(c.getCacheDir(), NAME);
    }

    @Override public boolean onCreate() { return true; }

    @Override
    public ParcelFileDescriptor openFile(Uri u, String mode) throws FileNotFoundException {
        if (!NAME.equals(u.getLastPathSegment())) throw new FileNotFoundException();
        int m = mode.contains("w") ? ParcelFileDescriptor.MODE_READ_WRITE | ParcelFileDescriptor.MODE_CREATE
                | ParcelFileDescriptor.MODE_TRUNCATE : ParcelFileDescriptor.MODE_READ_ONLY;
        return ParcelFileDescriptor.open(file(getContext()), m);
    }

    @Override
    public Cursor query(Uri u, String[] p, String s, String[] a, String o) {
        File f = file(getContext());
        MatrixCursor c = new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        c.addRow(new Object[]{NAME, f.length()});
        return c;
    }

    @Override public String getType(Uri u) { return "image/jpeg"; }
    @Override public Uri insert(Uri u, ContentValues v) { return null; }
    @Override public int delete(Uri u, String s, String[] a) { return 0; }
    @Override public int update(Uri u, ContentValues v, String s, String[] a) { return 0; }
}
