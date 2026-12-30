'use strict';
(async () => {
  const $ = (id) => document.getElementById(id);
  const canvas = $('sky'), term = $('term'), panel = $('panel');
  const query = new URLSearchParams(location.search);
  const WRAP = 131072;                        // same as TIME_WRAP in the shader
  // ?shader=<id> previews <id>.frag; ?bg=light shows it on hanji paper
  const name = /^[a-z_]+$/.test(query.get('shader') || '') ? query.get('shader') : 'night_sky';
  const light = query.get('bg') === 'light';
  const BACKGROUND = light ? [244 / 255, 238 / 255, 224 / 255, 1] : [7 / 255, 11 / 255, 24 / 255, 1];
  if (light) document.body.classList.add('light');
  if (name !== 'night_sky') {
    for (const id of ['stars', 'meteor', 'milky']) $(id).parentElement.hidden = true;
  }
  const freeze = query.get('freeze') === '1';
  if (query.get('panel') === '0') panel.hidden = true;

  const fail = (message, detail) => {
    console.error(message, detail || '');
    $('error').textContent = detail ? `${message}\n${detail}` : message;
    $('error').hidden = false;
  };

  const gl = canvas.getContext('webgl2', { antialias: false, alpha: false });
  if (!gl) return fail('이 브라우저에서는 WebGL2를 사용할 수 없어 배경을 그릴 수 없습니다. 최신 브라우저를 쓰거나 하드웨어 가속을 켜 주세요.');

  let source;
  try {
    const response = await fetch(`${name}.frag`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    source = await response.text();
  } catch (error) {
    return fail('셰이더 파일을 불러오지 못했습니다. 파일을 직접 열지 말고 로컬 웹 서버로 열어 주세요.', error.message);
  }

  const program = gl.createProgram();
  const vertex = `#version 300 es
  void main() { gl_Position = vec4(vec2(gl_VertexID & 1, gl_VertexID >> 1) * 4.0 - 1.0, 0.0, 1.0); }`;
  for (const [type, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, source]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, code);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) return fail('셰이더 컴파일에 실패했습니다.', gl.getShaderInfoLog(shader));
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return fail('셰이더 연결에 실패했습니다.', gl.getProgramInfoLog(program));
  gl.useProgram(program);

  const uniform = Object.fromEntries(['Time', 'Scale', 'Resolution', 'Background', 'uBrightness', 'uStars', 'uMilky', 'uMeteor', 'uTextDim', 'uTextRect']
    .map((name) => [name, gl.getUniformLocation(program, name)]));

  let time = (Math.max(Number(query.get('t')) || 0, 0)) % WRAP;
  let paused = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let frame = 0, last = null;

  const draw = () => {
    const scale = window.devicePixelRatio || 1;
    const width = Math.round(canvas.clientWidth * scale), height = Math.round(canvas.clientHeight * scale);
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    gl.viewport(0, 0, width, height);
    gl.uniform1f(uniform.Time, time);
    gl.uniform1f(uniform.Scale, scale);
    gl.uniform2f(uniform.Resolution, width, height);
    gl.uniform4fv(uniform.Background, BACKGROUND);
    gl.uniform1f(uniform.uBrightness, Number($('brightness').value));
    gl.uniform1f(uniform.uStars, Number($('stars').value));
    gl.uniform1f(uniform.uMilky, Number($('milky').value));
    gl.uniform1f(uniform.uMeteor, Number($('meteor').value));
    gl.uniform1f(uniform.uTextDim, $('dim').checked ? 1 : 0);
    // the port reads text alpha; here the dimmed area is one soft box around the sample text
    let rect = [0, 0, 0, 0];
    if (!term.hidden) {
      const range = document.createRange();
      range.selectNodeContents(term);
      const box = range.getBoundingClientRect();
      rect = [box.x, box.y, Math.min(box.width, term.clientWidth), box.height].map((v) => v * scale);
    }
    gl.uniform4fv(uniform.uTextRect, rect);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };

  const tick = (now) => {
    if (last !== null) time = (time + Math.min((now - last) / 1000, 0.1) * Number($('speed').value)) % WRAP;
    last = now;
    draw();
    frame = requestAnimationFrame(tick);
  };

  const update = () => {                      // start or stop the loop to match the current state
    cancelAnimationFrame(frame);
    last = null;
    $('pauseButton').textContent = paused ? '재생' : '멈춤';
    if (document.hidden) return;
    if (paused || freeze) draw();
    else frame = requestAnimationFrame(tick);
  };

  $('pauseButton').addEventListener('click', () => { paused = !paused; update(); });
  $('textButton').addEventListener('click', () => {
    term.hidden = !term.hidden;
    $('textButton').textContent = term.hidden ? '글자 보이기' : '글자 숨기기';
    update();
  });
  panel.addEventListener('input', update);
  document.addEventListener('visibilitychange', update);
  addEventListener('resize', update);
  await document.fonts.ready;                 // the text box is measured, so fonts must be in
  update();
  document.body.dataset.ready = '1';
})();
