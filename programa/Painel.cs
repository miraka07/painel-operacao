// O painel como programa do Windows: a tela do painel e, dentro dela, o YouTube e o Facebook do Garimpo.
// Usa o WebView2, o motor de páginas que já vem no Windows. Nada aqui curte, comenta, rola, digita ou finge ser outro navegador.
// Uso: Painel.exe <endereço do painel> <pasta dos logins>.  Para refazer: csc /target:winexe /platform:x64 /win32icon:../web/painel.ico /win32manifest:Painel.manifest /r:Microsoft.Web.WebView2.Core.dll /r:System.Web.Extensions.dll Painel.cs
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

[assembly: System.Reflection.AssemblyTitle("Painel da operação")]
[assembly: System.Reflection.AssemblyProduct("Painel da operação")]

/// Um pedaço da janela com uma página dentro.
class Pagina : Panel {
    public CoreWebView2Controller Controle;
    public CoreWebView2 Web { get { return Controle == null ? null : Controle.CoreWebView2; } }
    public string Pedida; // endereço que chegou enquanto a página ainda era criada
    public bool Lendo;
    int canto = -1; Size medida;

    public Pagina() { BackColor = Color.FromArgb(9, 10, 9); }

    public async Task Criar(CoreWebView2Environment motor) {
        Controle = await motor.CreateCoreWebView2ControllerAsync(Handle);
        Controle.DefaultBackgroundColor = BackColor;
        Controle.Bounds = ClientRectangle;
        Controle.IsVisible = Visible;
        Web.Profile.PreferredColorScheme = CoreWebView2PreferredColorScheme.Dark;
        Web.Settings.IsStatusBarEnabled = false;
    }

    public void Cantos(int raio) {
        if (raio == canto && medida == Size) return;
        canto = raio; medida = Size;
        Region velha = Region;
        if (raio < 1) { Region = null; } else {
            IntPtr g = CreateRoundRectRgn(0, 0, Width + 1, Height + 1, raio * 2, raio * 2);
            Region = Region.FromHrgn(g); DeleteObject(g);
        }
        if (velha != null) velha.Dispose();
    }

    protected override void OnResize(EventArgs e) { base.OnResize(e); if (Controle != null) Controle.Bounds = ClientRectangle; }
    protected override void OnVisibleChanged(EventArgs e) { base.OnVisibleChanged(e); if (Controle != null) Controle.IsVisible = Visible; }

    [DllImport("gdi32.dll")] static extern IntPtr CreateRoundRectRgn(int a, int b, int c, int d, int e, int f);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr o);
}

class Janela : Form {
    // O que a página conta de si: endereço, título e autor do vídeo que está à vista. Só lê.
    const string FICHA = @"(() => {
      const yt = location.hostname.endsWith('youtube.com'), s = yt ? 'yt-reel-channel-bar-view-model a[href^=""/@""], ytd-reel-video-renderer[is-active] a[href^=""/@""], ytd-watch-metadata ytd-channel-name a, ytm-slim-owner-renderer a' : '[role=""main""] h2 a[role=""link""]';
      let autor = '';
      for (const a of document.querySelectorAll(s)) { const r = a.getBoundingClientRect(), t = a.textContent.trim(); if (t && r.width && r.bottom > 0 && r.top < innerHeight) { autor = t.slice(0, 120); break; } }
      const t = document.title.replace(/^\(\d+\+?\)\s*/, '').replace(/\s*[-|]\s*(YouTube|Facebook)$/, '').trim();
      return {url: location.href, titulo: /^(YouTube|Facebook)?$/.test(t) ? '' : t.slice(0, 300), autor};
    })()";
    const string PAUSA = "for (const v of document.querySelectorAll('video')) if (!v.paused) { v.dataset.painel = '1'; v.pause(); }";
    const string SEGUE = "for (const v of document.querySelectorAll('video[data-painel]')) { delete v.dataset.painel; v.play().catch(() => {}); }";

    readonly string endereco, pasta;
    readonly Uri casa;
    readonly Pagina painel = new Pagina { Dock = DockStyle.Fill };
    readonly Dictionary<string, Pagina> sites = new Dictionary<string, Pagina>();
    readonly JavaScriptSerializer json = new JavaScriptSerializer();
    readonly System.Windows.Forms.Timer pulso = new System.Windows.Forms.Timer { Interval = 1000 };
    Task<CoreWebView2Environment> motor;
    string atual = ""; bool aVista; Pagina foco;
    public static int Saida; // 3: não deu para abrir a tela aqui; quem chamou usa outro caminho

    public Janela(string endereco, string pasta) {
        this.endereco = endereco; this.pasta = pasta; casa = new Uri(endereco);
        Text = "Painel da operação"; BackColor = Color.FromArgb(9, 10, 9);
        AutoScaleMode = AutoScaleMode.None; MinimumSize = new Size(420, 420); Size = new Size(1280, 720);
        StartPosition = FormStartPosition.CenterScreen; WindowState = FormWindowState.Maximized;
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception) { }
        Controls.Add(painel);
        pulso.Tick += (o, e) => Contar();
    }

    protected override void OnHandleCreated(EventArgs e) { base.OnHandleCreated(e); int sim = 1, preto = 0x0A0A09, claro = 0xF3F5F4; DwmSetWindowAttribute(Handle, 20, ref sim, 4); DwmSetWindowAttribute(Handle, 35, ref preto, 4); DwmSetWindowAttribute(Handle, 34, ref preto, 4); DwmSetWindowAttribute(Handle, 36, ref claro, 4); } // barra do Windows na cor do painel

    protected override void OnLoad(EventArgs e) { base.OnLoad(e); Ligar(); }
    protected override void OnActivated(EventArgs e) {
        base.OnActivated(e); Pagina p = foco != null && foco.Visible && foco.Controle != null ? foco : painel;
        try { if (p.Controle != null) p.Controle.MoveFocus(CoreWebView2MoveFocusReason.Programmatic); } catch (Exception) { }
    }

    async void Ligar() {
        try {
            await painel.Criar(await Motor("programa"));
            painel.Controle.GotFocus += (o, a) => { foco = painel; };
            CoreWebView2 w = painel.Web;
            w.WebMessageReceived += Ouvir;
            w.PermissionRequested += (o, a) => { if (a.PermissionKind == CoreWebView2PermissionKind.Microphone && Nosso(a.Uri)) { a.State = CoreWebView2PermissionState.Allow; a.Handled = true; } }; // o ditado da revisão; só a tela do painel, nunca os sites
            w.DocumentTitleChanged += (o, a) => { Text = w.DocumentTitle.Length > 0 ? w.DocumentTitle : "Painel da operação"; };
            w.NavigationStarting += (o, a) => { if (Nosso(a.Uri)) Esconder(); else { a.Cancel = true; Fora(a.Uri); } };
            w.NavigationCompleted += async (o, a) => { if (!a.IsSuccess && a.WebErrorStatus != CoreWebView2WebErrorStatus.OperationCanceled) { await Task.Delay(2000); if (!IsDisposed) w.Navigate(endereco); } };
            w.NewWindowRequested += (o, a) => { if (!Nosso(a.Uri)) { a.Handled = true; Fora(a.Uri); } };
            w.ProcessFailed += (o, a) => {
                if (a.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited) w.Reload();
                else if (a.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited) { pulso.Stop(); Esconder(); painel.Controle = null; BeginInvoke(new Action(Ligar)); }
            };
            w.Navigate(endereco); painel.Controle.MoveFocus(CoreWebView2MoveFocusReason.Programmatic); pulso.Start();
        } catch (Exception) { Saida = 3; Close(); }
    }

    Task<CoreWebView2Environment> Motor(string nome) { return CoreWebView2Environment.CreateAsync(null, Path.Combine(pasta, nome), new CoreWebView2EnvironmentOptions(null, "pt-BR")); }

    bool Nosso(string url) { Uri u; return Uri.TryCreate(url, UriKind.Absolute, out u) && u.Scheme == casa.Scheme && u.Host == casa.Host && u.Port == casa.Port; }

    static string Rede(string url) {
        Uri u; if (!Uri.TryCreate(url, UriKind.Absolute, out u) || u.Scheme != "https") return null;
        if (u.Host == "labs.google" || u.Host == "flow.google" || u.Host == "flow.google.com") return "flow";
        foreach (string r in new[] { "youtube", "facebook", "pinterest" }) if (u.Host == r + ".com" || u.Host.EndsWith("." + r + ".com")) return r;
        return null;
    }

    /// Link que não é do painel abre no Edge, na pasta que o painel sempre usou.
    void Fora(string url) {
        Uri u; if (!Uri.TryCreate(url, UriKind.Absolute, out u) || u.Scheme != "https" && u.Scheme != "http") return;
        try { Process.Start(new ProcessStartInfo("msedge.exe", "--user-data-dir=\"" + Path.Combine(pasta, "app") + "\" --no-first-run --no-default-browser-check --disable-sync \"" + u.AbsoluteUri + "\"") { UseShellExecute = true }); } catch (Exception) { }
    }

    Pagina Aberto { get { Pagina p; return sites.TryGetValue(atual, out p) ? p : null; } }

    async void Ouvir(object o, CoreWebView2WebMessageReceivedEventArgs e) {
        if (!Nosso(e.Source)) return;
        try {
            var m = json.DeserializeObject(e.WebMessageAsJson) as Dictionary<string, object>;
            object f; if (m == null || !m.TryGetValue("g", out f)) return;
            Pagina s = Aberto;
            switch (f as string) {
                case "abrir": await Abrir(m["url"] as string); break;
                case "onde": Onde(N(m, "x"), N(m, "y"), N(m, "l"), N(m, "a"), N(m, "canto"), true.Equals(m["ve"])); break;
                case "voltar": if (s != null && s.Web != null && s.Web.CanGoBack) s.Web.GoBack(); break;
                case "recarregar": if (s != null && s.Web != null) s.Web.Reload(); break;
                case "frente": if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Maximized; Activate(); break;
            }
        } catch (Exception x) { Dizer("erro", x.Message); }
    }

    static int N(Dictionary<string, object> m, string c) { return Math.Max(-30000, Math.Min(30000, Convert.ToInt32(m[c]))); }

    async Task Abrir(string url) {
        string r = Rede(url); if (r == null) throw new ArgumentException("Este endereço não abre aqui dentro.");
        bool volta = r != atual && sites.ContainsKey(r) && (url == "https://www.youtube.com/shorts" || url == "https://www.facebook.com/reel/" || r == "pinterest" || r == "flow"); // trocar de site volta para onde estava
        if (r != atual && Aberto != null) Parar(Aberto);
        atual = r;
        if (volta) { Mostrar(); Contar(); return; }
        Pagina p;
        if (!sites.TryGetValue(r, out p)) {
            sites[r] = p = new Pagina { Visible = false }; Controls.Add(p); p.CreateControl(); p.BringToFront();
            try {
                if (motor == null) motor = Motor("garimpo");
                p.Pedida = url; await p.Criar(await motor); p.Web.IsMuted = true;
            } catch (Exception) { sites.Remove(r); Controls.Remove(p); p.Dispose(); motor = null; if (atual == r) atual = ""; throw; }
            CoreWebView2 w = p.Web;
            w.NewWindowRequested += (o, a) => { a.Handled = true; if (a.IsUserInitiated && a.Uri.StartsWith("https://")) w.Navigate(a.Uri); }; // nada abre fora da área
            w.NavigationStarting += (o, a) => { if (!a.Uri.StartsWith("https://") && !a.Uri.StartsWith("about:")) a.Cancel = true; };
            w.LaunchingExternalUriScheme += (o, a) => { a.Cancel = true; };
            p.Controle.GotFocus += (o, a) => { foco = p; };
            w.ProcessFailed += (o, a) => {
                if (a.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited) w.Reload();
                else if (a.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited) BeginInvoke(new Action(Caiu));
            };
            url = p.Pedida;
        } else if (p.Web == null) { p.Pedida = url; return; } // ainda abrindo: vale o último pedido
        p.Web.Navigate(url); Mostrar(); Contar();
    }

    /// O motor das páginas do Garimpo fechou: joga fora as páginas mortas para o próximo clique abrir de novo.
    void Caiu() {
        if (sites.Count == 0) return;
        foreach (Pagina p in sites.Values) { Controls.Remove(p); p.Controle = null; p.Dispose(); }
        sites.Clear(); motor = null; atual = ""; foco = null; Dizer("erro", "A página fechou sozinha. Abra de novo."); Contar();
    }

    Rectangle lugar; int raio;

    void Onde(int x, int y, int l, int a, int canto, bool ve) {
        if (ve) { lugar = new Rectangle(x, y, l, a); raio = canto; }
        aVista = ve && l > 99 && a > 99; Mostrar();
    }

    void Mostrar() {
        foreach (var s in sites) if (s.Key != atual || !aVista) Parar(s.Value);
        Pagina p = Aberto; if (p == null || p.Web == null || !aVista) return;
        if (p.Bounds != lugar) p.Bounds = lugar;
        p.Cantos(raio); p.Web.IsMuted = false;
        if (!p.Visible) { p.Visible = true; p.BringToFront(); var _ = p.Web.ExecuteScriptAsync(SEGUE); }
    }

    static void Parar(Pagina p) {
        if (!p.Visible) return;
        if (p.Web != null) { p.Web.IsMuted = true; var _ = p.Web.ExecuteScriptAsync(PAUSA); }
        p.Visible = false;
    }

    void Esconder() { aVista = false; Mostrar(); }

    /// A cada segundo, conta ao painel o que está aberto.
    async void Contar() {
        Pagina p = Aberto; string r = atual;
        try {
            if (painel.Web == null) return;
            foreach (Pagina s in sites.Values) if (!s.Visible && s.Web != null) { var _ = s.Web.ExecuteScriptAsync(PAUSA); } // página que terminou de carregar escondida também fica quieta
            if (p == null || p.Web == null) { Mandar(new Dictionary<string, object> { { "g", "estado" }, { "rede", r }, { "abrindo", p != null } }); return; }
            object ficha = null;
            string lida = Rede(p.Web.Source);
            if (!p.Lendo && (lida == "youtube" || lida == "facebook")) {
                p.Lendo = true; Task<string> leitura = p.Web.ExecuteScriptAsync(FICHA); var _ = Solta(p, leitura);
                if (await Task.WhenAny(leitura, Task.Delay(3000)) == leitura) ficha = json.DeserializeObject(leitura.Result);
            }
            if (r == atual) Mandar(new Dictionary<string, object> { { "g", "estado" }, { "rede", r }, { "pagina", lida }, { "volta", p.Web.CanGoBack }, { "vista", p.Visible }, { "ficha", ficha } });
        } catch (Exception) { /* a página trocou no meio da leitura: a próxima volta lê de novo */ }
    }

    static async Task Solta(Pagina p, Task leitura) { try { await leitura; } catch (Exception) { } p.Lendo = false; }

    void Dizer(string g, string texto) { Mandar(new Dictionary<string, object> { { "g", g }, { "texto", texto } }); }

    void Mandar(Dictionary<string, object> m) { if (!IsDisposed && painel.Web != null && Nosso(painel.Web.Source)) painel.Web.PostWebMessageAsJson(json.Serialize(m)); }

    protected override void OnMove(EventArgs e) {
        base.OnMove(e);
        if (painel.Controle != null) painel.Controle.NotifyParentWindowPositionChanged();
        foreach (Pagina p in sites.Values) if (p.Controle != null) p.Controle.NotifyParentWindowPositionChanged();
    }

    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr j, int a, ref int v, int t);
}

static class Programa {
    [STAThread]
    static int Main(string[] a) {
        Uri u;
        if (a.Length < 2 || !Uri.TryCreate(a[0], UriKind.Absolute, out u) || !u.IsLoopback) return 2; // só abre o painel deste computador
        bool nova;
        using (new Mutex(true, "PainelDaOperacao-" + u.Port, out nova)) {
            if (!nova) return 0;
            Application.EnableVisualStyles();
            try { Rodar(a[0], Path.GetFullPath(a[1])); return Janela.Saida; } catch (IOException) { return 3; } catch (BadImageFormatException) { return 3; } // faltou uma das peças ao lado do programa
        }
    }

    [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
    static void Rodar(string endereco, string pasta) { Application.Run(new Janela(endereco, pasta)); }
}
