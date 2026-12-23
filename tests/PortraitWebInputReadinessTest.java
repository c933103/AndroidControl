import java.nio.file.Files;
import java.nio.file.Path;
import org.androidcontrol.app.control.PortraitWebInputReadiness;

public final class PortraitWebInputReadinessTest {
    private static final String TARGET = "org.androidcontrol.regression.target";
    private static final String HOST = "org.androidcontrol.app";
    private static final String GAME = "f4ebb87 " + TARGET + "/" + TARGET + ".RegressionGame";
    private static final String HEAD = "Input Dispatcher State:\n  DispatchEnabled: true\n"
        + "  DispatchFrozen: false\n  FocusedDisplayId: 4\n  FocusedWindows:\n    displayId=4, name='" + GAME
        + "'\n  FocusRequests:\n    displayId=4, name='" + GAME + "' result='OK'\n"
        + "  Display: 4\n    logicalSize=320x561\n    Windows:\n";
    private static final String ROW = "      0: name='" + GAME + "', id=565, displayId=4,"
        + " inputConfig=0x0, alpha=1.00, touchableRegion=[0,0][320,561], hasToken=true, touchOcclusionMode=BLOCK_UNTRUSTED\n";
    private static final String SINK = "      1: name='40c86c7 ActivityRecordInputSink "
        + HOST + "/.control.PortraitFocusActivity', id=563, displayId=4,"
        + " inputConfig=NO_INPUT_CHANNEL | NOT_FOCUSABLE, hasToken=false, touchOcclusionMode=BLOCK_UNTRUSTED\n";
    private static final String BRIDGE = SINK.replace("ActivityRecordInputSink ", "")
        .replace("/.control.", "/org.androidcontrol.app.control.");
    private static int checks;
    private static void expect(boolean expected, String dump) {
        ++checks;
        if (PortraitWebInputReadiness.hasTargetInput(dump, 4, TARGET, HOST) != expected) {
            throw new AssertionError("readiness case " + checks);
        }
    }
    public static void main(String[] args) throws Exception {
        expect(true, HEAD + ROW);
        expect(true, (HEAD + ROW).replace("\n", "\r\n"));
        expect(true, HEAD + ROW + "  Display: 0\n    Windows:\n" + SINK.replace("displayId=4", "displayId=0"));
        expect(false, HEAD + SINK + ROW);
        expect(false, HEAD + ROW + BRIDGE);
        expect(false, HEAD + ROW + ROW);
        expect(false, HEAD.replace("DispatchFrozen: false", "DispatchFrozen: true") + ROW);
        expect(false, HEAD.replace("DispatchEnabled: true", "DispatchEnabled: false") + ROW);
        expect(false, HEAD.replace("FocusedDisplayId: 4", "FocusedDisplayId: 0") + ROW);
        expect(false, HEAD.replace("FocusedWindows:", "Previous Focus:") + ROW);
        expect(false, (HEAD + ROW).replace(TARGET, TARGET + ".neighbor"));
        expect(false, HEAD + ROW.replace("hasToken=true", "hasToken=false"));
        expect(false, HEAD + ROW.replace("inputConfig=0x0", "inputConfig=NOT_TOUCHABLE"));
        expect(false, HEAD + ROW.replace("touchableRegion=[0,0][320,561]", "touchableRegion=[]"));
        expect(false, HEAD + ROW.replace("displayId=4", "displayId=44"));
        expect(false, HEAD + ROW.replace("name='" + GAME, "name='stale " + TARGET + "/.RegressionGame"));
        expect(false, HEAD.replace("    Windows:", "") + ROW);
        expect(false, HEAD + ROW.replace("alpha=1.00", "alpha=0.00"));
        expect(false, HEAD + ROW.replace("[320,561]", "[0,561]"));
        expect(false, null);
        if (args.length == 1) expect(true, Files.readString(Path.of(args[0])));
        System.out.println("PASS " + checks + " portrait WebView input readiness fixtures");
    }
}
