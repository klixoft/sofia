// The panel's markup, copied from the local panel (plugins/sofia/app/sofia/web.py, PAGE).
// lib/panel-client.ts drives it.
export const MARKUP = `<div class="wrap">
  <header>
    <div class="brand">
      <div class="logo">S<i id="alive"></i></div>
      <div><h1>Sofia</h1><small id="sub">banner project dispatcher · MRM → Claude → Flow</small></div>
    </div>
    <div class="controls">
      <button class="btn" id="pause"></button>
      <div class="seg" title="Auto: Sofia takes new tickets and Rework Needed herself. Manual: she only lists them and starts what you pick.">
        <button data-mode="auto">🤖 Auto</button><button data-mode="manual">✋ Manual</button>
      </div>
      <select id="model" title="Coordinator model: applies from the next run"></select>
      <button class="btn primary" id="check">🔄 Check MRM now</button>
      <span class="me" id="me"></span><a class="btn small" href="/api/auth/signout">Sign out</a>
    </div>
  </header>
  <div id="banners"></div>
  <div class="strip" id="strip"></div>
  <main>
    <section class="panel">
      <h2><span class="grow">Projects</span><label style="text-transform:none;letter-spacing:0;font-weight:400"><input type="checkbox" id="showdone"> approved and closed</label></h2>
      <div class="list" id="list"></div>
    </section>
    <section class="panel">
      <h2><button class="btn small back" id="back">← General</button><span class="grow" id="feedtitle">General</span><a class="flow" id="feedlink" target="_blank"></a></h2>
      <div class="hint" id="feedhint"></div>
      <div class="feed" id="feed"></div>
      <div class="file" id="filebox"></div>
      <div class="compose">
        <button class="btn" id="attach" title="Attach a file (PDF, image, document)">📎</button>
        <input type="file" id="fileinput" hidden>
        <textarea id="text" rows="1" placeholder="Message to Sofia…"></textarea>
        <button class="btn primary" id="send">Send</button>
      </div>
    </section>
  </main>
</div>
<div class="toast" id="toast"></div>
`;
