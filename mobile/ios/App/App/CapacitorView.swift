import SwiftUI
import Capacitor

public struct CapacitorView: UIViewControllerRepresentable {
    public func makeUIViewController(context: Context) -> CAPBridgeViewController {
        AppBridgeViewController()
    }

    public func updateUIViewController(_ vc: CAPBridgeViewController, context: Context) {}
}

// H3: 가장자리 스와이프로 웹 히스토리 뒤로(앱 안 한 단계 뒤로, web/src/app/back-nav.ts).
// Capacitor 설정에는 이 옵션이 없어 하위 클래스에서 켠다.
class AppBridgeViewController: CAPBridgeViewController {
    override func capacitorDidLoad() {
        webView?.allowsBackForwardNavigationGestures = true
    }
}
