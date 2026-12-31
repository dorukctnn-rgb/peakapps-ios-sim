import UIKit
import WebKit
func log(_ s: String) { print("PDF: " + s); fflush(stdout) }
final class VC: UIViewController, UIScrollViewDelegate, WKNavigationDelegate {
  var web: WKWebView!; var tag = "load"; var n = 0
  override var supportedInterfaceOrientations: UIInterfaceOrientationMask { .all }
  func state(_ why: String) { let s = web.scrollView
    log("\(why) off=\(Int(s.contentOffset.x)),\(Int(s.contentOffset.y)) size=\(s.contentSize.width)x\(s.contentSize.height) frame=\(Int(s.frame.width))x\(Int(s.frame.height)) zoom=\(s.zoomScale) min=\(s.minimumZoomScale) max=\(s.maximumZoomScale) inset=\(s.contentInset.top),\(s.adjustedContentInset.top)") }
  var opened = false
  func scrollViewDidScroll(_ s: UIScrollView) {
    if !opened, s.contentSize.width > 0, abs(s.contentSize.width / s.zoomScale - 980) > 0.5 { opened = true; let unit = s.contentSize.width / s.frame.width / s.zoomScale
      state("OPEN"); web.evaluateJavaScript("window.scrollTo({left:0,top:\(Int(1000 * unit)),behavior:'smooth'});true") { _, e in log("open err=\(String(describing: e))") } }
 n += 1; if n <= 6 || n % 12 == 0 { state("didScroll[\(tag)] #\(n)") } }
  func step(_ t: Double, _ name: String, _ f: @escaping () -> Void) {
    DispatchQueue.main.asyncAfter(deadline: .now() + t) { self.state("END \(self.tag) events=\(self.n)"); self.tag = name; self.n = 0; f() } }
  override func viewDidLoad() {
    super.viewDidLoad(); view.backgroundColor = .gray
    let url = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("p.pdf")
    let r = UIGraphicsPDFRenderer(bounds: CGRect(x: 0, y: 0, width: 595, height: 842))
    try! r.writePDF(to: url) { c in for p in 1...6 { c.beginPage(); for i in 0..<28 {
      ("Page \(p) row \(i + 1)" as NSString).draw(at: CGPoint(x: 40, y: 20 + i * 29), withAttributes: [.font: UIFont.systemFont(ofSize: 16)]) } } }
    let cfg = WKWebViewConfiguration()
    web = WKWebView(frame: view.bounds.inset(by: UIEdgeInsets(top: 100, left: 0, bottom: 200, right: 0)), configuration: cfg)
    web.autoresizingMask = [.flexibleWidth, .flexibleHeight]; web.navigationDelegate = self
    web.scrollView.delegate = self; web.scrollView.contentInsetAdjustmentBehavior = .never
    view.addSubview(web); web.loadFileURL(url, allowingReadAccessTo: url)
    DispatchQueue.main.asyncAfter(deadline: .now() + 25) { self.state("before") }
    let js = { (s: String) in self.web.evaluateJavaScript(s) { r, e in log("js \(s) -> \(String(describing: r)) err=\(e?.localizedDescription ?? "-")") } }
    step(4 + 25, "scroll900") { log("views \(self.web.scrollView.subviews.map { String(describing: type(of: $0)) })"); js("document.contentType + ' ' + document.documentElement.outerHTML.slice(0,300)"); self.web.scrollView.setContentOffset(CGPoint(x: 0, y: 900), animated: true) }
    step(7 + 25, "jsScroll300") { js("window.scrollTo(0,300);[scrollY,innerWidth,document.documentElement.scrollHeight].join()") }
    step(9 + 25, "zoom2") { self.web.scrollView.setZoomScale(2, animated: true) }
    step(12 + 25, "jsScroll500z") { self.web.scrollView.setContentOffset(CGPoint(x: 201, y: 300), animated: false); js("window.scrollTo({left:scrollX,top:500,behavior:'smooth'});[scrollX,scrollY].join()") }
    step(14 + 25, "zoom1") { self.web.scrollView.setZoomScale(1, animated: true) }
    step(17 + 25, "rotate") { self.view.window!.windowScene!.requestGeometryUpdate(.iOS(interfaceOrientations: .landscapeRight)) { log("rotate err \($0)") } }
    step(21 + 25, "resizeback") { self.view.window!.windowScene!.requestGeometryUpdate(.iOS(interfaceOrientations: .portrait)) { log("rotate err \($0)") } }
    step(25 + 25, "done") { log("DONE") }
  }
  func webView(_ w: WKWebView, didFinish n: WKNavigation!) { state("didFinish"); for i in 0..<14 { DispatchQueue.main.asyncAfter(deadline: .now() + Double(i) * 0.25) { w.evaluateJavaScript("[innerWidth,document.documentElement.clientWidth,document.documentElement.scrollHeight,scrollY].join()") { r, _ in log("ready? \(i) \(String(describing: r)) size=\(w.scrollView.contentSize.width)") } } } }
}
class SD: UIResponder, UIWindowSceneDelegate { var window: UIWindow?
  func scene(_ s: UIScene, willConnectTo x: UISceneSession, options: UIScene.ConnectionOptions) { window = UIWindow(windowScene: s as! UIWindowScene); window!.rootViewController = VC(); window!.makeKeyAndVisible() } }
class AD: UIResponder, UIApplicationDelegate {
  func application(_ a: UIApplication, configurationForConnecting s: UISceneSession, options: UIScene.ConnectionOptions) -> UISceneConfiguration { let c = UISceneConfiguration(name: nil, sessionRole: s.role); c.delegateClass = SD.self; return c } }
UIApplicationMain(CommandLine.argc, CommandLine.unsafeArgv, nil, NSStringFromClass(AD.self))
