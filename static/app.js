"use strict";

const menu = document.querySelector(".menu-toggle");
menu?.addEventListener("click", () => {
  const open = document.querySelector(".sidebar").classList.toggle("open");
  menu.setAttribute("aria-expanded", String(open));
});

const survey = document.querySelector("#survey-form");
if (survey) setupSurvey(survey);

function setupSurvey(form) {
  form.noValidate = true;
  const panels = [...form.querySelectorAll("[data-step]")];
  const links = [...document.querySelectorAll("[data-step-link]")];
  const next = document.querySelector("#next-step");
  const back = document.querySelector("#back-step");
  const submit = document.querySelector("#submit-survey");
  const message = form.querySelector(".survey-error");
  const notes = document.querySelector("#other-notes");
  const scenarios = [...form.querySelectorAll('[name="scenarios"]')];
  const lastStep = panels.length - 1;
  const nextLabels = ["网络需求", "出口 IP", "合规初筛"];
  const key = "sd-wan-survey-login-draft";
  let step = 0;

  function hydrate(values) {
    if (!values.scenarios && values.case) {
      values = { ...values, scenarios: [...values.case, ...(values.additional ?? [])] };
    }
    for (const input of form.elements) {
      if (!input.name || !Object.hasOwn(values, input.name) || input.name === "csrf") continue;
      if (input.type === "checkbox" || input.type === "radio") {
        input.checked = values[input.name].includes(input.value);
      } else {
        input.value = values[input.name][0];
      }
    }
  }

  function render(updateFocus = false) {
    panels.forEach((panel, i) => { panel.hidden = i !== step; });
    links.forEach((link, i) => {
      link.classList.toggle("current", i === step);
      link.classList.toggle("done", i < step);
      link.disabled = i > step;
      if (i === step) link.setAttribute("aria-current", "step");
      else link.removeAttribute("aria-current");
    });
    back.hidden = step === 0;
    next.hidden = step === lastStep;
    submit.hidden = step !== lastStep;
    next.querySelector("span").textContent = step < lastStep ? "下一步：" + nextLabels[step] : "";
    message.hidden = true;
    message.classList.replace("success", "danger");
    if (updateFocus) {
      const heading = panels[step].querySelector("h2");
      heading.tabIndex = -1;
      heading.focus();
    }
  }

  function toggle(id, show, required = false) {
    const group = document.getElementById(id);
    group.hidden = !show;
    for (const control of group.querySelectorAll("input,select,textarea")) {
      control.disabled = !show;
      control.required = show && (required || control.name === "ip_count");
    }
  }

  function updateFields() {
    const cases = scenarios.filter(input => input.checked).map(input => input.value);
    const other = cases.includes("other");
    form.elements.notes.required = other;
    notes.querySelector("span").textContent = other ? "补充说明（必填）" : "补充说明（选填）";
    const live = cases.includes("live");
    form.elements.streams.required = live;
    form.elements.streams.min = live ? "1" : "0";
    if (live) document.querySelector("#traffic-details").open = true;
    toggle("stream-quality", Number(form.elements.streams.value) > 0 || live);
    toggle("ip-count", form.elements.ip.value === "native");
    toggle("overseas-cities", ["existing", "planned"].includes(form.elements.overseas.value), true);
    const multiSite = Number(form.elements.sites.value) > 1;
    toggle("site-distribution", multiSite);
    if (multiSite) document.querySelector("#market-details").open = true;
    toggle("data-type-group", form.elements.sensitive.value === "yes");
    toggle("data-review", ["yes", "unknown"].includes(form.elements.sensitive.value));
    form.elements.data_notes.required = form.elements.localization.value === "reviewed";
  }

  function showError(text, focus) {
    message.textContent = text;
    message.hidden = false;
    focus?.focus();
    return false;
  }

  function valid(index) {
    const panel = panels[index];
    if (index === 0 && !scenarios.some(input => input.checked)) {
      return showError("请至少选择一个应用场景。", scenarios[0]);
    }
    for (const input of panel.querySelectorAll("input,textarea,select")) {
      if (input.disabled) continue;
      if (!input.checkValidity() || (input.required && !input.value.trim())) {
        const group = input.closest("details");
        if (group) group.open = true;
        if (!input.value.trim()) return showError("请填写当前步骤中的必填项。", input);
        input.reportValidity();
        return false;
      }
    }
    const selected = form.querySelectorAll('[name="destinations"]:checked');
    if (index === 1) {
      const markets = ["market", "market_2", "market_3"].some(name => form.elements[name].value);
      if (!markets && !selected.length) return showError("请选择目标市场或至少一个候选落地地区。", form.elements.market);
      if (form.elements.layout.value === "multi" && selected.length < 2) {
        return showError("多地同时落地时，请勾选至少两个地区。", form.querySelector('[name="destinations"]'));
      }
      const peak = Number(form.elements.peak_terminals.value);
      const total = Number(form.elements.terminal_count.value);
      if (total && total < peak) {
        return showError("预计接入终端总数不能少于峰值在线终端数。", form.elements.terminal_count);
      }
      if (Number(form.elements.meetings.value) > peak) {
        document.querySelector("#traffic-details").open = true;
        return showError("并发会议终端数不能超过单站峰值在线终端数。", form.elements.meetings);
      }
    }
    if (index === 3 && form.elements.sensitive.value === "yes" && !form.querySelector('[name="data_types"]:checked')) {
      return showError("请选择承载的数据类型，可选择「类型待确认」。", form.querySelector('[name="data_types"]'));
    }
    return true;
  }

  links.forEach((link, i) => link.addEventListener("click", () => {
    step = i;
    render(true);
  }));
  next.addEventListener("click", () => {
    if (valid(step)) {
      step++;
      render(true);
    }
  });
  back.addEventListener("click", () => { step--; render(true); });
  form.addEventListener("change", updateFields);
  form.addEventListener("input", () => {
    if (message.classList.contains("danger")) message.hidden = true;
  });
  document.querySelector("#fill-example").addEventListener("click", () => {
    form.reset();
    hydrate({ scenarios: ["commerce", "media", "messaging"], company: ["示例跨境商贸"], origin: ["深圳市"],
      sites: ["1"], market: ["southeast-asia"], peak_terminals: ["12"], terminal_count: ["20"], baseline: ["10"], destinations: ["hk", "sg"],
      ip: ["native"], ip_count: ["1"], ip_evidence: ["customer"], fixed: ["yes"], dedicated: ["yes"],
      platforms: ["Amazon 店铺后台、海外社媒、WhatsApp Business"], sensitive: ["no"], localization: ["none"] });
    updateFields();
    step = 0;
    render(true);
    message.textContent = "示例已填入，可逐步查看并修改。";
    message.classList.replace("danger", "success");
    message.hidden = false;
  });
  form.addEventListener("submit", (event) => {
    if (step !== lastStep) {
      event.preventDefault();
      next.click();
      return;
    }
    for (let i = 0; i < panels.length; i++) {
      step = i;
      render();
      if (!valid(i)) {
        event.preventDefault();
        return;
      }
    }
    if (form.dataset.signedIn !== "true") {
      event.preventDefault();
      const payload = {};
      for (const [name, value] of new FormData(form)) {
        if (name !== "csrf") (payload[name] ??= []).push(value);
      }
      try { sessionStorage.setItem(key, JSON.stringify(payload)); } catch {}
      window.location.assign("/login");
    }
  });
  const submitted = document.querySelector("#submitted-survey");
  if (submitted) {
    hydrate(JSON.parse(submitted.dataset.values));
  } else if (form.dataset.signedIn === "true") {
    try {
      const draft = sessionStorage.getItem(key);
      sessionStorage.removeItem(key);
      if (draft) {
        const values = JSON.parse(draft);
        hydrate(values);
        step = values.peak_terminals ? lastStep : 1;
      }
    } catch {}
  }
  updateFields();
  render();
}

const tariffForm = document.querySelector("#tariff-form");
if (tariffForm) {
  const { region, bandwidth, native_ip: nativeIp, active, ai, rate_mode: mode } = tariffForm.elements;
  const bands = [...tariffForm.querySelectorAll("[data-band]")];
  const renderTariffs = () => {
    const useBands = mode.value === "bands";
    document.querySelector("#tariff-bands").hidden = !useBands;
    document.querySelector("#tariff-flat").hidden = useBands;
    for (const field of bands) {
      field.disabled = !useBands;
      field.required = useBands;
    }
    bandwidth.disabled = useBands;
    bandwidth.required = !useBands;
  };
  const fill = () => {
    const values = region.selectedOptions[0].dataset;
    mode.value = values.mode ?? "bands";
    bandwidth.value = values.bandwidth ?? "";
    nativeIp.value = values.native ?? "";
    active.checked = values.active !== "0";
    ai.checked = values.ai === "1";
    for (const field of bands) {
      field.value = region.selectedOptions[0].getAttribute("data-band-" + field.dataset.band) ?? "";
    }
    renderTariffs();
  };
  mode.addEventListener("change", renderTariffs);
  renderTariffs();
  region.addEventListener("change", fill);
  document.querySelectorAll(".tariff-edit").forEach((button) => {
    button.addEventListener("click", () => {
      region.value = button.dataset.region;
      fill();
      (mode.value === 'bands' ? bands[0] : bandwidth).focus();
    });
  });
}

document.querySelectorAll("[data-utc]").forEach((cell) => {
  const timestamp = new Date(cell.dataset.utc.replace(" ", "T") + "Z");
  cell.textContent = new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", dateStyle: "short", timeStyle: "short"
  }).format(timestamp);
});

const canvas = document.querySelector("#network-visual");
if (canvas) new ResizeObserver(() => drawNetwork(canvas)).observe(canvas);

function drawNetwork(surface) {
  const { width, height } = surface.getBoundingClientRect();
  const scale = Math.min(window.devicePixelRatio || 1, 2);
  surface.width = width * scale;
  surface.height = height * scale;
  const ctx = surface.getContext("2d");
  ctx.scale(scale, scale);
  const x = width * 0.685;
  const y = height * 0.65;
  const radius = height * 0.69;
  const toRad = Math.PI / 180;
  const globe = ctx.createRadialGradient(x - radius * .23, y - radius * .33, 5, x, y, radius * 1.67);
  globe.addColorStop(0, "#a08afb68");
  globe.addColorStop(.54, "#6a53df25");
  globe.addColorStop(1, "#a08afb00");
  ctx.fillStyle = globe;
  ctx.fillRect(0, 0, width, height);

  function project(lat, lon) {
    const a = lat * toRad;
    const b = (lon - 53) * toRad;
    const east = Math.cos(a) * Math.sin(b);
    const north = Math.sin(a);
    const front = Math.cos(a) * Math.cos(b);
    return [
      x + (east * .97 + north * .16) * radius,
      y - (north * .94 - front * .3 - east * .14) * radius,
      front * .94 + north * .32
    ];
  }

  for (let lat = -68; lat <= 80; lat += 3) {
    const gap = 3 / Math.cos(lat * toRad);
    for (let lon = -180; lon < 180; lon += gap) {
      const [px, py, depth] = project(lat, lon);
      if (depth < 0) continue;
      const ridge = Math.sin(lon * .084 + lat * .05) + Math.cos(lat * .17 - lon * .057)
        + .48 * Math.sin(lon * .31 + lat * .26);
      const opacity = (ridge > .12 ? .28 : .085) * (.3 + depth * .7);
      ctx.fillStyle = "rgba(201,183,255," + opacity + ")";
      ctx.beginPath();
      ctx.arc(px, py, ridge > .12 ? 1.12 : .65, 0, 2 * Math.PI);
      ctx.fill();
    }
  }

  ctx.lineWidth = 1;
  ctx.strokeStyle = "#c7b7ff34";
  ctx.beginPath();
  ctx.arc(x, y, radius, Math.PI, Math.PI * 2.04);
  ctx.stroke();
  const points = [
    [width * .27, height * .78], [x - radius * .52, y - radius * .42],
    [x + radius * .12, y - radius * .21], [x + radius * .53, y + radius * .19],
    [x + radius * .64, y - radius * .52], [width * .95, height * .39],
    [x - radius * .18, y + radius * .34]
  ];
  for (const [from, to, lift] of [[0, 2, 67], [1, 4, 74], [2, 3, 37], [2, 5, 62], [1, 6, 15], [6, 3, 35], [3, 5, 45]]) {
    const [ax, ay] = points[from];
    const [bx, by] = points[to];
    const path = ctx.createLinearGradient(ax, ay, bx, by);
    path.addColorStop(0, "#b9a1ff22");
    path.addColorStop(.5, "#c8b6ffb8");
    path.addColorStop(1, "#efe7ff80");
    ctx.strokeStyle = path;
    ctx.beginPath();
    ctx.moveTo(ax, ay);
    ctx.quadraticCurveTo((ax + bx) / 2, Math.min(ay, by) - lift, bx, by);
    ctx.stroke();
  }
  points.forEach(([px, py], i) => {
    const halo = ctx.createRadialGradient(px, py, 0, px, py, 11);
    halo.addColorStop(0, "#e5d8ffb0");
    halo.addColorStop(1, "#b298ff00");
    ctx.fillStyle = halo;
    ctx.fillRect(px - 11, py - 11, 22, 22);
    ctx.fillStyle = i === 2 ? "#fff" : "#d9c6ff";
    ctx.beginPath();
    ctx.arc(px, py, i === 2 ? 3.3 : 2, 0, Math.PI * 2);
    ctx.fill();
  });
}
