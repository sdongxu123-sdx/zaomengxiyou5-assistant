package com.lanyue.workbench;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;

public final class UpdateFileProvider extends ContentProvider {
    static final String NAME="Lanyue-Android.apk";
    static File apk(android.content.Context c){return new File(c.getFilesDir(),"workbench/data/software-update/"+NAME);}
    private File file(Uri uri) throws FileNotFoundException {
        if(!("/"+NAME).equals(uri.getPath()))throw new FileNotFoundException();
        File f=apk(getContext());if(!f.isFile())throw new FileNotFoundException();return f;
    }
    @Override public boolean onCreate(){return true;}
    @Override public String getType(Uri u){return "application/vnd.android.package-archive";}
    @Override public ParcelFileDescriptor openFile(Uri u,String mode)throws FileNotFoundException{
        if(!"r".equals(mode))throw new FileNotFoundException();return ParcelFileDescriptor.open(file(u),ParcelFileDescriptor.MODE_READ_ONLY);
    }
    @Override public Cursor query(Uri u,String[] projection,String selection,String[] args,String sort){
        try{File f=file(u);String[] cols=projection==null?new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE}:projection;
            MatrixCursor c=new MatrixCursor(cols);Object[] row=new Object[cols.length];for(int i=0;i<cols.length;i++){
                if(OpenableColumns.DISPLAY_NAME.equals(cols[i]))row[i]=NAME;
                else if(OpenableColumns.SIZE.equals(cols[i]))row[i]=f.length();
            }c.addRow(row);return c;
        }catch(FileNotFoundException e){return null;}
    }
    @Override public Uri insert(Uri u,ContentValues v){throw new UnsupportedOperationException();}
    @Override public int update(Uri u,ContentValues v,String s,String[] a){throw new UnsupportedOperationException();}
    @Override public int delete(Uri u,String s,String[] a){throw new UnsupportedOperationException();}
}
