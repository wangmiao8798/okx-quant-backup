import py_compile

# Fix routes.py - change /api/account to /account
path = "/opt/okx_quant/web/routes.py"
with open(path) as f:
    c = f.read()
c = c.replace('@router.get("/api/account")', '@router.get("/account")')
with open(path, "w") as f:
    f.write(c)

# Fix index.html - add account data display to dashboard
html_path = "/opt/okx_quant/web/static/index.html"
with open(html_path) as f:
    html = f.read()

# Add account data to dashboard status bar
# Find the status bar section and append account balance
old_status = 'html += "<div class=status-bar><span>??: <span'
new_status = 'html += "<div class=status-bar id=statusBar><span>??: <span'
html = html.replace(old_status, new_status)

# Add after the dashboard page loads account data
old_script = "function loadAll() { loadDash(); loadStrat(); }"
new_script = """function loadAll() { loadDash(); loadStrat(); loadAccount(); }
function loadAccount() {
  api("/account").then(function(r){
    if (!r || r.code!==0) return;
    var b = r.balance || {};
    var p = r.positions || [];
    var sb = document.getElementById("statusBar");
    if (!sb) return;
    var posStr = p.map(function(x){return x.side+x.qty.toFixed(0)}).join(" | ") || "\\u65e0";
    sb.innerHTML += "<span>\\u6743\\u76ca: $"+b.eq.toFixed(2)+"</span><span>\\u53ef\\u7528: $"+b.avail.toFixed(2)+"</span><span>\\u4f4d\\u7f6e: "+posStr+"</span>";
  });
}"""
html = html.replace(old_script, new_script)

with open(html_path, "w") as f:
    f.write(html)

print("Route + dashboard fixed")
