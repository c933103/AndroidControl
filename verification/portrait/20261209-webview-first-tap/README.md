# Android 13: separate delayed bridge launch from delayed bridge exit

Hosted workflow [48229253615](https://github.com/c933103/AndroidControl/actions/runs/48229253615), diagnostic head 654564f4c93288b7818a23e73661da69ae379462. The APK source revisions were unchanged. Both outputs matched the workflow's archive SHA-256 independently. Run `compare-timing.py` beside control.zip and alpha.zip with their own separately extracted `web-return-witness.txt` files, or inspect the derived `timing.json`. No raw screenshots or Android internals are republished here.

| Candidate and WebView launch mode | Close to bridge start | Bridge start to back-callback removal | Close to first received UP |
|---|---:|---:|---:|
| Existing, new task | 22 ms | 171 ms | 339 ms |
| Existing, same task | 1,469 ms | 95 ms | 1,647 ms |
| Zero-alpha, new task | 110 ms | 1,575 ms | 1,953 ms |
| Zero-alpha, same task | 61 ms | 1,558 ms | 1,681 ms |

The control's delayed same-task return followed the **opposite** focus bridge by only 835 ms. The preceding bridge's callback had already been removed 702 ms before close. On close the service saw desired game root 21 and actual physical root 20. The two bridge starts were 2,304 ms apart. The [verified service](https://github.com/c933103/AndroidControl/blob/7da502739520466154e53e6e6825357ff162be2e/manager/src/main/java/org/androidcontrol/app/control/AndroidControlService.kt#L573-L592) shares one two-second quiet period across both directions. That guard prevented an immediate request in the affected state; the exact return wake is not itself timed or attributed beyond the observed trace. Current master uses the same guard. The alpha-only lane had the opposite problem: prompt starts but ~1.56 s to removal, consistent with the safety deadline and not evidence of the exact lifecycle callback responsible.

The similar same-task totals alone would disguise both problems. The app received both DOWN and UP in the inspected trials, after the test's focus-ready check; no overlap/drop was reproduced. This leaves the earlier genuine first-tap drop and Android 15 recorder work open.

Next app experiment: deduplicate the same still-active focus attempt, but do not suppress a new authorized request for the other display once the old attempt is proven settled, its bridge task is absent, and the same host/session still owns the foreground. Keep actual in-flight, lock, Home, dialog and ownership protection. Compare ordinary quick and slow WebView returns in both directions using the same emulated build, tap delivery plus overlap controls, and leave any fallback delay as a safety backstop, not the acceptance predicate.
