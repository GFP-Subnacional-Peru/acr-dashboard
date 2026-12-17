(() => {
  'use strict';

  const API = '/api/atd';
  const MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Setiembre', 'Octubre', 'Noviembre', 'Diciembre'];
  const COLOR = { antropica: '#e53935', natural: '#1e88e5', falsa: '#9e9e9e', pendiente: '#fb8c00' };
  const TEXTO = { antropica: 'Pérdida antrópica', natural: 'Pérdida natural', falsa: 'Falsa alerta', pendiente: 'Pendiente' };

  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = (v, d = 2) => Number(v || 0).toLocaleString('es-PE', { minimumFractionDigits: d, maximumFractionDigits: d });
  const ha = (v) => `${num(v)} ha`;
  const fecha = (iso) => (iso ? iso.slice(0, 10).split('-').reverse().join('/') : '–');
  const clase = (p) => (p.estado === 'pendiente' ? 'pendiente' : p.resultado || 'pendiente');

  function utmCrudo(lat, lon) {
    const la = Number(lat);
    const lo = Number(lon);
    if (!Number.isFinite(la) || !Number.isFinite(lo)) return null;
    const a = 6378137;
    const f = 1 / 298.257223563;
    const k0 = 0.9996;
    const e2 = f * (2 - f);
    const ep2 = e2 / (1 - e2);
    const zone = Math.floor((lo + 180) / 6) + 1;
    const lon0 = ((zone - 1) * 6 - 180 + 3) * Math.PI / 180;
    const latR = la * Math.PI / 180;
    const lonR = lo * Math.PI / 180;
    const sen = Math.sin(latR);
    const cos = Math.cos(latR);
    const tan = Math.tan(latR);
    const N = a / Math.sqrt(1 - e2 * sen * sen);
    const T = tan * tan;
    const C = ep2 * cos * cos;
    const A = (lonR - lon0) * cos;
    const e4 = e2 * e2;
    const e6 = e4 * e2;
    const M = a * ((1 - e2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * latR
      - (3 * e2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * Math.sin(2 * latR)
      + (15 * e4 / 256 + 45 * e6 / 1024) * Math.sin(4 * latR)
      - (35 * e6 / 3072) * Math.sin(6 * latR));
    const este = k0 * N * (A + (1 - T + C) * A ** 3 / 6 + (5 - 18 * T + T * T + 72 * C - 58 * ep2) * A ** 5 / 120) + 500000;
    let norte = k0 * (M + N * tan * (A * A / 2 + (5 - T + 9 * C + 4 * C * C) * A ** 4 / 24 + (61 - 58 * T + T * T + 600 * C - 330 * ep2) * A ** 6 / 720));
    if (la < 0) norte += 10000000;
    return { zone, hemi: la < 0 ? 'S' : 'N', este: Math.round(este), norte: Math.round(norte) };
  }

  function utmDe(lat, lon) {
    const u = utmCrudo(lat, lon);
    if (!u) return '';
    const metros = (n) => n.toLocaleString('es-PE');
    return `${u.zone}${u.hemi}  ${metros(u.este)} E  ${metros(u.norte)} N`;
  }

  function partesUtm(lat, lon) {
    const u = utmCrudo(lat, lon);
    if (!u) return null;
    return { zona: `${u.zone}${u.hemi}`, este: String(u.este), norte: String(u.norte) };
  }

  function metrosDe(texto) {
    const s = String(texto || '').trim();
    if (!s) return NaN;
    if (/^\d{1,3}(\.\d{3})+$/.test(s)) return Number(s.replace(/\./g, ''));
    return Number(s.replace(/\s/g, '').replace(',', '.'));
  }

  function geoDeUtm(zonaTexto, esteTexto, norteTexto) {
    const m = String(zonaTexto || '').trim().toUpperCase().match(/^(\d{1,2})\s*([NS])?$/);
    const este = metrosDe(esteTexto);
    const norte = metrosDe(norteTexto);
    if (!m || !Number.isFinite(este) || !Number.isFinite(norte)) return null;
    const zone = Number(m[1]);
    const sur = (m[2] || 'S') !== 'N';
    if (zone < 1 || zone > 60 || este < 100000 || este > 900000 || norte < 0 || norte > 10000000) return null;
    const a = 6378137;
    const f = 1 / 298.257223563;
    const k0 = 0.9996;
    const e2 = f * (2 - f);
    const ep2 = e2 / (1 - e2);
    const e1 = (1 - Math.sqrt(1 - e2)) / (1 + Math.sqrt(1 - e2));
    const x = este - 500000;
    let y = norte;
    if (sur) y -= 10000000;
    const M = y / k0;
    const mu = M / (a * (1 - e2 / 4 - 3 * e2 * e2 / 64 - 5 * e2 ** 3 / 256));
    const phi1 = mu
      + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * Math.sin(2 * mu)
      + (21 * e1 * e1 / 16 - 55 * e1 ** 4 / 32) * Math.sin(4 * mu)
      + (151 * e1 ** 3 / 96) * Math.sin(6 * mu)
      + (1097 * e1 ** 4 / 512) * Math.sin(8 * mu);
    const sen = Math.sin(phi1);
    const cos = Math.cos(phi1);
    const tan = Math.tan(phi1);
    const N = a / Math.sqrt(1 - e2 * sen * sen);
    const T = tan * tan;
    const C = ep2 * cos * cos;
    const R = a * (1 - e2) / (1 - e2 * sen * sen) ** 1.5;
    const D = x / (N * k0);
    const lat = phi1 - (N * tan / R) * (D * D / 2
      - (5 + 3 * T + 10 * C - 4 * C * C - 9 * ep2) * D ** 4 / 24
      + (61 + 90 * T + 298 * C + 45 * T * T - 252 * ep2 - 3 * C * C) * D ** 6 / 720);
    const lon0 = ((zone - 1) * 6 - 180 + 3) * Math.PI / 180;
    const lon = lon0 + (D - (1 + 2 * T + C) * D ** 3 / 6
      + (5 - 2 * C + 28 * T - 3 * C * C + 8 * ep2 + 24 * T * T) * D ** 5 / 120) / cos;
    return { lat: lat * 180 / Math.PI, lon: lon * 180 / Math.PI };
  }

  function ponerUtmFoto(lat, lon, nota) {
    const p = partesUtm(lat, lon);
    if (!p || !$('foto-zona')) return;
    $('foto-zona').value = p.zona;
    $('foto-este').value = p.este;
    $('foto-norte').value = p.norte;
    if ($('foto-utm-nota')) $('foto-utm-nota').textContent = nota || '';
  }

  function gpsDesdeTiff(view, inicio) {
    if (inicio + 8 > view.byteLength) return null;
    const orden = view.getUint16(inicio, false);
    const le = orden === 0x4949;
    if (!le && orden !== 0x4D4D) return null;
    const u16 = (o) => view.getUint16(inicio + o, le);
    const u32 = (o) => view.getUint32(inicio + o, le);
    if (u16(2) !== 42) return null;
    const leerIfd = (off) => {
      if (off < 8 || inicio + off + 2 > view.byteLength) return [];
      const n = u16(off);
      const tags = [];
      for (let i = 0; i < n; i += 1) {
        const p = off + 2 + i * 12;
        if (inicio + p + 12 > view.byteLength) break;
        tags.push({ tag: u16(p), tipo: u16(p + 2), n: u32(p + 4), val: u32(p + 8) });
      }
      return tags;
    };
    const gpsPtr = leerIfd(u32(4)).find((t) => t.tag === 0x8825);
    if (!gpsPtr) return null;
    const gps = leerIfd(gpsPtr.val);
    const tag = (id) => gps.find((t) => t.tag === id);
    const ascii = (t) => {
      if (!t) return '';
      if (t.n <= 4) {
        const bytes = le
          ? [t.val & 255, (t.val >> 8) & 255, (t.val >> 16) & 255, (t.val >> 24) & 255]
          : [(t.val >> 24) & 255, (t.val >> 16) & 255, (t.val >> 8) & 255, t.val & 255];
        return String.fromCharCode(...bytes.filter((b) => b));
      }
      let s = '';
      for (let i = 0; i < t.n && inicio + t.val + i < view.byteLength; i += 1) {
        const c = view.getUint8(inicio + t.val + i);
        if (!c) break;
        s += String.fromCharCode(c);
      }
      return s;
    };
    const racionales = (t) => {
      if (!t || t.tipo !== 5) return null;
      const out = [];
      for (let i = 0; i < t.n; i += 1) {
        const p = inicio + t.val + i * 8;
        if (p + 8 > view.byteLength) return null;
        const den = view.getUint32(p + 4, le);
        out.push(den ? view.getUint32(p, le) / den : 0);
      }
      return out;
    };
    const lat = racionales(tag(2));
    const lon = racionales(tag(4));
    if (!lat || !lon || lat.length < 3 || lon.length < 3) return null;
    const grados = (dms) => dms[0] + dms[1] / 60 + dms[2] / 3600;
    let la = grados(lat);
    let lo = grados(lon);
    if (ascii(tag(1)).toUpperCase().startsWith('S')) la = -la;
    if (ascii(tag(3)).toUpperCase().startsWith('W')) lo = -lo;
    if (Math.abs(la) > 90 || Math.abs(lo) > 180) return null;
    return { lat: la, lon: lo };
  }

  async function gpsDeArchivo(archivo) {
    const buf = await archivo.arrayBuffer();
    const v = new DataView(buf);
    if (v.byteLength >= 2 && v.getUint16(0) === 0xFFD8) {
      let o = 2;
      while (o + 4 < v.byteLength) {
        if (v.getUint8(o) !== 0xFF) break;
        const marca = v.getUint8(o + 1);
        if (marca === 0xDA || marca === 0xD9) break;
        if (marca === 0x01 || (marca >= 0xD0 && marca <= 0xD8)) { o += 2; continue; }
        const len = v.getUint16(o + 2);
        if (len < 2 || o + 2 + len > v.byteLength) break;
        if (marca === 0xE1 && len >= 8 && v.getUint32(o + 4) === 0x45786966) return gpsDesdeTiff(v, o + 10);
        o += 2 + len;
      }
    }
    if (v.byteLength >= 8 && v.getUint32(0) === 0x89504E47) {
      let o = 8;
      while (o + 12 <= v.byteLength) {
        const len = v.getUint32(o);
        if (v.getUint32(o + 4) === 0x65584966) return gpsDesdeTiff(v, o + 8);
        o += 12 + len;
      }
    }
    if (v.byteLength >= 12 && v.getUint32(0) === 0x52494646 && v.getUint32(8) === 0x57454250) {
      let o = 12;
      while (o + 8 <= v.byteLength) {
        const tipo = String.fromCharCode(v.getUint8(o), v.getUint8(o + 1), v.getUint8(o + 2), v.getUint8(o + 3));
        const len = v.getUint32(o + 4, true);
        if (tipo === 'EXIF') {
          let t = o + 8;
          if (t + 6 <= v.byteLength && v.getUint32(t) === 0x45786966) t += 6;
          return gpsDesdeTiff(v, t);
        }
        o += 8 + len + (len % 2);
      }
    }
    return null;
  }

  const irAlLogin = () => { location.assign('/login.html'); };
  const tokenCsrf = () => decodeURIComponent((document.cookie.split('; ').find((c) => c.startsWith('XSRF-TOKEN=')) || '').slice(11));

  async function api(ruta, fresco = false) {
    const r = await fetch(API + ruta, fresco ? { cache: 'reload' } : undefined);
    if (r.status === 401) { irAlLogin(); throw new Error('Sesión vencida'); }
    if (!r.ok) throw new Error(`${r.status} ${ruta}`);
    return r.json();
  }

  function toast(msg) {
    const t = $('toast');
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toast.t);
    toast.t = setTimeout(() => { t.hidden = true; }, 3200);
  }

  const st = {
    territorios: [], region: null, acr: null, ambito: 'ambos', anio: null, mes: null,
    periodos: [], periodosPorAcr: {}, eje: [], calAnio: null, resumen: null, geo: null, filtro: 'todas', alerta: null, escenas: [],
    pasoMax: 1, modo: 'consulta', catalogos: null,
    cl: { cola: [], idx: -1, hechas: {}, duda: {}, resultado: null, causa: null, conf: 1, bosque: 1, desdeRed: false, guardando: false },
  };

  /* ====================================================== MAPA */
  const mapa = L.map('mapa', { zoomControl: true, preferCanvas: false }).setView([-7.8, -74.8], 6);
  // Servicios ArcGIS sin caché de teselas: se pide cada tesela como un export con su bbox en EPSG:3857.
  const TeselaExport = L.TileLayer.extend({
    getTileUrl(c) {
      const t = this.getTileSize();
      const nw = mapa.options.crs.project(mapa.unproject([c.x * t.x, c.y * t.y], c.z));
      const se = mapa.options.crs.project(mapa.unproject([(c.x + 1) * t.x, (c.y + 1) * t.y], c.z));
      return `${this._url}?bbox=${nw.x},${se.y},${se.x},${nw.y}&bboxSR=3857&imageSR=3857&size=${t.x},${t.y}&${this.options.extra}`;
    },
  });
  // Escenas Sentinel-2 L2A de 2026 con nubosidad ≤ 30 %, la más reciente encima (archivo vivo de Esri).
  const S2_2026 = 'format=jpgpng&f=image'
    + `&mosaicRule=${encodeURIComponent(JSON.stringify({ mosaicMethod: 'esriMosaicAttribute', sortField: 'acquisitiondate', sortValue: '2099/12/31', ascending: true, where: "acquisitiondate >= timestamp '2026-01-01 00:00:00' AND cloudcover <= 0.3" }))}`
    // Sin DRA: el estiramiento por tesela deja costuras; el contraste se realza con CSS (.s2-2026).
    + `&renderingRule=${encodeURIComponent(JSON.stringify({ rasterFunction: 'Natural Color' }))}`;
  const bases = {
    esri: L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19, attribution: 'Esri World Imagery' }),
    s2026: new TeselaExport('https://sentinel.arcgis.com/arcgis/rest/services/Sentinel2/ImageServer/exportImage', { maxZoom: 18, maxNativeZoom: 16, extra: S2_2026, className: 's2-2026', attribution: 'Sentinel-2 L2A 2026 (nubes ≤ 30 %) · Copernicus / Esri' }),
    s2: L.tileLayer('https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg', { maxZoom: 17, attribution: 'Sentinel-2 cloudless 2024 · EOX (Copernicus)' }),
    topo: L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19, attribution: 'Esri' }),
    gris: L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png', { maxZoom: 19, attribution: '© OpenStreetMap · CARTO' }),
  };
  let base = bases.esri.addTo(mapa);
  const etiquetas = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19, opacity: .8 }).addTo(mapa);
  const geobosques = new TeselaExport('https://gis.bosques.gob.pe/server/rest/services/Interoperabilidad/alertas_tempranas_2026/MapServer/export', { maxZoom: 19, opacity: .95, extra: 'format=png32&transparent=true&f=image', attribution: 'ATD GeoBosques · MINAM' });

  const NOMBRE_LIMITE = {
    ACR_AA: 'ACR Ampiyacu Apayacu', ZI_AA: 'ZI Ampiyacu Apayacu',
    ACR_ANPCH: 'ACR Alto Nanay - Pintuyacu Chambira', ZI_ANPCH: 'ZI Alto Nanay - Pintuyacu Chambira',
    ACR_CTT: 'ACR Comunal Tamshiyacu Tahuayo', ZI_CTT: 'ZI Comunal Tamshiyacu Tahuayo',
    ACR_MK: 'ACR Maijuna Kichwa', ZI_MK: 'ZI Maijuna Kichwa',
    ACR_MPA: 'ACR Medio Putumayo Algodón',
    ACR_BSM: 'ACR Bosques de Shunté y Mishollo', ZI_BSM: 'ZI Bosques de Shunté y Mishollo',
    ACR_CE: 'ACR Cordillera Escalera', ZI_CE: 'ZI Cordillera Escalera',
    ACR_CHQ: 'ACR Choquequirao', ZI_CHQ: 'ZI Choquequirao',
    ACR_CHU: 'ACR Chuyapi Urusayhua', ZI_CHU: 'ZI Chuyapi Urusayhua',
    ACR_QK: "ACR Q'eros Kosñipata", ZI_QK: "ZI Q'eros Kosñipata",
  };

  const capaLimites = L.geoJSON(null, {
    style: (f) => {
      const p = f.properties || {};
      const sel = p.codigo === st.acr || p.codigo === (st.acr || '').replace('ACR_', 'ZI_');
      const esAcr = String(p.tipo || p.layer || '').toUpperCase() === 'ACR';
      return {
        color: esAcr ? '#2E7D32' : '#616161',
        weight: esAcr ? 2.5 : 2,
        opacity: sel || !st.acr ? 1 : .4,
        fill: false,
      };
    },
    onEachFeature: (f, l) => {
      const p = f.properties || {};
      const nombre = p.nombre || NOMBRE_LIMITE[p.codigo] || p.codigo;
      l.bindTooltip(nombre, { sticky: true });
    },
  }).addTo(mapa);

  const capaAlertas = L.featureGroup().addTo(mapa);
  const capaPuntos = L.featureGroup().addTo(mapa);
  const capaPropuesta = L.geoJSON(null, {
    interactive: false,
    smoothFactor: 2.6,
    style: {
      color: '#e8b931', weight: 1.7, opacity: .95,
      dashArray: '6 7', lineCap: 'round', lineJoin: 'round',
      fillOpacity: 0,
    },
  });
  const capaIa = L.geoJSON(null, {
    style: (f) => {
      const e = f.properties?.estado;
      return {
        color: e === 'confirmada' ? '#2e7d32' : (e === 'descartada' ? '#9e9e9e' : '#0277bd'),
        weight: 2, fillColor: '#4fc3f7', fillOpacity: e === 'descartada' ? 0.05 : 0.25,
        dashArray: e === 'candidata' ? '4 4' : null,
      };
    },
    onEachFeature: (f, l) => {
      const p = f.properties || {};
      const ventana = p.t2 ? ` · Sentinel ${p.t2}` : '';
      const revision = p.estado === 'confirmada' ? 'revisada' : 'en revisión';
      l.bindTooltip(`Alertas GFP Subnacional · ${p.codigo || ''} · ${p.superficie_ha || '?'} ha · ${revision}${ventana}`, { sticky: true });
    },
  });
  const marcas = new Map();

  function lecturaDe(codigo) {
    return propuestasRed && propuestasRed[codigo];
  }
  function textoRed(codigo) {
    const p = lecturaDe(codigo);
    if (!p) return 'Sin lectura de la red';
    return `La red sugiere ${p.causa} · ${Math.round(Number(p.probabilidad) * 100)} %`;
  }
  function colorCausa(nombre) {
    const pal = {
      Agricultura: '#C2410C', Ganadería: '#C2255C', 'Extracción forestal': '#1C7ED6',
      Natural: '#0B9DB0', 'Falsa alerta': '#9e9e9e',
    };
    return pal[nombre] || '#00592F';
  }
  function colorPunto(p) {
    const r = lecturaDe(p.codigo);
    return r ? colorCausa(r.causa) : '#00592F';
  }
  function decisionGestor(causa, dias) {
    const ir = 'El gestor decide si el equipo del ACR va a esa zona en el siguiente patrullaje.';
    const porCausa = {
      Agricultura: ['Decisión: ¿se verifica una chacra?', `${ir} Si va, el equipo busca cultivo nuevo, quema reciente o un lindero recién abierto.`],
      Ganadería: ['Decisión: ¿se verifica pasto o ganado?', `${ir} Si va, el equipo busca pasto, cerco o presencia de ganado.`],
      'Extracción forestal': ['Decisión: ¿se verifica extracción de madera?', `${ir} Si va, el equipo busca claros dispersos, trocha o madera cortada.`],
      'Vía de acceso': ['Decisión: ¿se verifica un camino nuevo?', `${ir} Si va, el equipo busca trocha o camino recién abierto.`],
      Transporte: ['Decisión: ¿se verifica un camino nuevo?', `${ir} Si va, el equipo busca trocha o camino recién abierto.`],
      Minería: ['Decisión: ¿se verifica actividad minera?', `${ir} Si va, el equipo busca poza, socavón o maquinaria.`],
      Hidrocarburos: ['Decisión: ¿se verifica una instalación?', `${ir} Si va, el equipo busca plataforma, ducto o campamento.`],
      'Incendio antrópico': ['Decisión: ¿se verifica una quema?', `${ir} Si va, el equipo busca cicatriz de quema o cultivo recién abierto con fuego.`],
      'Ocupación humana': ['Decisión: ¿se verifica una ocupación?', `${ir} Si va, el equipo busca vivienda o desbosque de asentamiento.`],
      Natural: ['Decisión: no tratarla como chacra', 'El gestor puede no usar el patrullaje de chacra en esta alerta. Si se revisa, se busca cauce, derrumbe o árboles caídos.'],
      'Falsa alerta': ['Decisión: no movilizar por esta alerta', 'La red no ve pérdida de bosque en el recorte. El gestor puede dejar el equipo en las alertas que sí sugieren una actividad.'],
    };
    const par = causa && porCausa[causa];
    const titulo = par ? par[0] : (causa ? `Decisión: ¿se verifica ${causa.toLowerCase()}?` : 'Todavía no hay causal para decidir');
    let que = par ? par[1] : (causa
      ? `${ir} Si va, el equipo busca señales de esa actividad y las deja en el reporte.`
      : 'Sin lectura de la red no hay causal para mandar al equipo. Primero se miran el antes y el después.');
    if (dias != null && dias > 45) que += ` La imagen tiene ${dias} días. El gestor puede ir con esta escena o esperar la siguiente.`;
    else if (dias != null) que += ` La imagen es de hace ${dias} días.`;
    return { titulo, que };
  }

  function diasDesde(iso) {
    if (!iso) return null;
    const t = new Date(`${String(iso).slice(0, 10)}T12:00:00`);
    if (Number.isNaN(t.getTime())) return null;
    return Math.max(0, Math.round((Date.now() - t.getTime()) / 86400000));
  }

  function estiloAlerta(p, sel) {
    return {
      color: sel ? '#ffffff' : '#e53935',
      weight: sel ? 3.2 : 2.4,
      fillColor: '#e53935',
      fillOpacity: sel ? 0.28 : 0.16,
    };
  }

  function abrirDesdeMapa(codigo, ev) {
    if (ev) L.DomEvent.stop(ev);
    if (st.modo === 'clasificar') abrirClasificacion(codigo);
    else verAlerta(codigo);
  }

  function codigoCercano(latlng, px) {
    const aqui = mapa.latLngToContainerPoint(latlng);
    let mejor = null;
    let dist = px;
    marcas.forEach((m, codigo) => {
      const q = mapa.latLngToContainerPoint(m.punto.getLatLng());
      const d = aqui.distanceTo(q);
      if (d <= dist) { dist = d; mejor = codigo; }
    });
    return mejor;
  }

  function dibujarAlertas(features) {
    capaAlertas.clearLayers();
    capaPuntos.clearLayers();
    marcas.clear();
    features.forEach((f) => {
      const p = f.properties;
      const poli = L.geoJSON(f, { style: () => estiloAlerta(p, false) });
      const punto = L.circleMarker([p.lat, p.lon], {
        radius: radioPunto(), color: '#fff', weight: 1.5, fillColor: colorPunto(p), fillOpacity: .95,
      });
      const lectura = textoRed(p.codigo);
      poli.bindTooltip(`${p.codigo} · ${ha(p.superficie_ha)} · ${lectura}`);
      punto.bindTooltip(`${p.codigo} · ${lectura}`);
      [poli, punto].forEach((l) => l.on('click', (ev) => abrirDesdeMapa(p.codigo, ev)));
      capaAlertas.addLayer(poli);
      capaPuntos.addLayer(punto);
      marcas.set(p.codigo, { poli, punto, p });
    });
    if (ed.codigo && (ed.capa || ed.redibujando)) {
      const oculta = marcas.get(ed.codigo);
      if (oculta) {
        capaAlertas.removeLayer(oculta.poli);
        capaPuntos.removeLayer(oculta.punto);
      }
    }
    ajustarPuntos();
    if (mapa.hasLayer(capaAlertas)) capaAlertas.bringToFront();
    if (mapa.hasLayer(capaPuntos)) capaPuntos.bringToFront();
  }

  mapa.on('click', (e) => {
    if (st.modo !== 'clasificar' || ed.capa || ed.redibujando) return;
    const codigo = codigoCercano(e.latlng, 64);
    if (codigo) abrirClasificacion(codigo);
  });

  // En pantallas angostas el panel flota sobre el mapa: el encuadre debe dejar libre lo que tapa.
  function encuadre(margen) {
    const tapado = $('panel').classList.contains('oculto') ? 0
      : Math.max(0, $('panel').getBoundingClientRect().right - $('mapa').getBoundingClientRect().left);
    return { paddingTopLeft: [tapado + margen, margen], paddingBottomRight: [margen, margen], duration: .8 };
  }

  function resaltar(codigo) {
    marcas.forEach(({ poli, p }, c) => poli.setStyle(estiloAlerta(p, c === codigo)));
    const m = marcas.get(codigo);
    if (m) {
      m.poli.bringToFront();
      mapa.flyToBounds(m.poli.getBounds(), { ...encuadre(80), maxZoom: 16 });
    }
  }

  function radioPunto() {
    const z = mapa.getZoom();
    if (z >= 15) return 6;
    if (z >= 12) return 7;
    if (z >= 9) return 8;
    return 10;
  }

  function ajustarPuntos() {
    const ver = $('c-alertas').checked;
    if (ver && !mapa.hasLayer(capaPuntos)) mapa.addLayer(capaPuntos);
    if (!ver && mapa.hasLayer(capaPuntos)) mapa.removeLayer(capaPuntos);
    const r = radioPunto();
    capaPuntos.eachLayer((l) => { if (l.setRadius) l.setRadius(r); });
    const prop = $('c-propuesta');
    const verProp = !!prop && prop.checked && mapa.getZoom() >= 14;
    if (verProp && !mapa.hasLayer(capaPropuesta)) mapa.addLayer(capaPropuesta);
    if (!verProp && mapa.hasLayer(capaPropuesta)) mapa.removeLayer(capaPropuesta);
    capaAlertas.bringToFront();
    if (mapa.hasLayer(capaPuntos)) capaPuntos.bringToFront();
    if (mapa.hasLayer(capaIa)) capaIa.bringToFront();
  }
  mapa.on('zoomend', ajustarPuntos);

  /* Cuadrícula EXA, zonificación y sectores: sin relleno. En satélite la línea es clara; en el mapa claro, negra. */
  const lienzoRef = L.canvas({ padding: 0.15 });
  function tonoRef() {
    const v = document.querySelector('input[name=base]:checked');
    const id = v ? v.value : 'esri';
    return (id === 'topo' || id === 'gris') ? '#1a1a1a' : '#efe6d0';
  }
  function estiloRef(clave) {
    const color = tonoRef();
    if (clave === 'zon') return { color, weight: 2.3, opacity: .92, fill: false };
    if (clave === 'sec') return { color, weight: 2, opacity: .92, dashArray: '7 5', fill: false };
    return { color, weight: 1.2, opacity: .88, fill: false };
  }
  const capaRef = {
    exa: L.geoJSON(null, { interactive: false, renderer: lienzoRef, style: () => estiloRef('exa') }),
    zon: L.geoJSON(null, { interactive: false, renderer: lienzoRef, style: () => estiloRef('zon') }),
    sec: L.geoJSON(null, { interactive: false, renderer: lienzoRef, style: () => estiloRef('sec') }),
  };
  const etiquetasRef = L.layerGroup();
  const refDatos = {};
  const refCarga = {};
  const refClave = {};
  let refGen = 0;
  const REF = {
    exa: { url: '/limites/exa.geojson', caja: 'c-exa', ley: 'ley-exa', zoom: 10, zoomEtiqueta: 13, tope: 12000, cupo: 50 },
    zon: { url: '/limites/zonif.geojson', caja: 'c-zon', ley: 'ley-zon', zoom: 8, zoomEtiqueta: 10, tope: 2000, cupo: 36 },
    sec: { url: '/limites/sectores.geojson', caja: 'c-sec', ley: 'ley-sec', zoom: 8, zoomEtiqueta: 9, tope: 400, cupo: 24 },
  };

  function cajaGeom(g) {
    let minx = Infinity, miny = Infinity, maxx = -Infinity, maxy = -Infinity;
    const rec = (c) => {
      if (typeof c[0] === 'number') {
        if (c[0] < minx) minx = c[0];
        if (c[1] < miny) miny = c[1];
        if (c[0] > maxx) maxx = c[0];
        if (c[1] > maxy) maxy = c[1];
      } else c.forEach(rec);
    };
    rec(g.coordinates);
    return [minx, miny, maxx, maxy];
  }

  function centroGeom(g) {
    const anillo = g.type === 'Polygon' ? g.coordinates[0] : (g.coordinates[0] && g.coordinates[0][0]);
    if (!anillo || !anillo.length) return [0, 0];
    let x = 0, y = 0;
    const n = anillo.length > 1 ? anillo.length - 1 : anillo.length;
    for (let i = 0; i < n; i++) { x += anillo[i][0]; y += anillo[i][1]; }
    return [y / n, x / n];
  }

  function cruza(caja, b) {
    return caja[0] <= b.getEast() && caja[2] >= b.getWest() && caja[1] <= b.getNorth() && caja[3] >= b.getSouth();
  }

  function asegurarRef(clave) {
    if (refDatos[clave]) return Promise.resolve();
    if (!refCarga[clave]) {
      refCarga[clave] = fetch(REF[clave].url).then(async (r) => {
        if (!r.ok) throw new Error(clave);
        const gj = await r.json();
        refDatos[clave] = (gj.features || []).map((f) => ({
          acr: f.properties.acr,
          label: f.properties.label,
          geometry: f.geometry,
          caja: cajaGeom(f.geometry),
          centro: centroGeom(f.geometry),
        }));
      });
    }
    return refCarga[clave];
  }

  function pintarEtiquetasRef() {
    etiquetasRef.clearLayers();
    const z = mapa.getZoom();
    const b = mapa.getBounds();
    const centro = mapa.getCenter();
    const acr = acrDeReferencia();
    let puestos = 0;
    ['sec', 'zon', 'exa'].forEach((clave) => {
      const def = REF[clave];
      const caja = $(def.caja);
      if (!caja || !caja.checked || !refDatos[clave] || z < def.zoomEtiqueta) return;
      const cerca = refDatos[clave].filter((f) => (!acr || f.acr === acr) && cruza(f.caja, b));
      cerca.sort((a, c) => centro.distanceTo(a.centro) - centro.distanceTo(c.centro));
      cerca.slice(0, def.cupo).forEach((f) => {
        const punto = L.circleMarker(f.centro, { radius: 0, stroke: false, fill: false, interactive: false });
        punto.bindTooltip(f.label, { permanent: true, direction: 'center', className: 'etiq-ref', opacity: 1 });
        etiquetasRef.addLayer(punto);
        puestos += 1;
      });
    });
    if (puestos && !mapa.hasLayer(etiquetasRef)) etiquetasRef.addTo(mapa);
    if (!puestos && mapa.hasLayer(etiquetasRef)) mapa.removeLayer(etiquetasRef);
  }

  function acrDeReferencia() {
    if (st.modo === 'clasificar') return st.acr && String(st.acr).startsWith('ACR_') ? st.acr : null;
    const sel = $('f-acr') ? $('f-acr').value : 'todas';
    if (!sel || sel === 'todas') return null;
    if (String(sel).startsWith('ZI_')) return sel.replace('ZI_', 'ACR_');
    return String(sel).startsWith('ACR_') ? sel : null;
  }

  async function pintarReferencia() {
    const gen = ++refGen;
    const z = mapa.getZoom();
    const b = mapa.getBounds();
    const acr = acrDeReferencia();
    const activas = [];
    for (const clave of Object.keys(REF)) {
      const def = REF[clave];
      const caja = $(def.caja);
      const filtro = $(`f-${def.caja}`);
      const activo = !!(caja && caja.checked);
      document.querySelectorAll(`.${def.ley}`).forEach((nodo) => { nodo.hidden = !activo; });
      if (filtro && filtro.checked !== activo) filtro.checked = activo;
      if (!activo) {
        if (mapa.hasLayer(capaRef[clave])) mapa.removeLayer(capaRef[clave]);
        refClave[clave] = '';
        continue;
      }
      activas.push(clave);
    }
    try {
      await Promise.all(activas.map((clave) => asegurarRef(clave)));
    } catch {
      toast('No se pudo cargar la capa');
      return;
    }
    if (gen !== refGen) return;
    for (const clave of activas) {
      const def = REF[clave];
      const firma = acr && z >= def.zoom
        ? `${acr}|fijo`
        : (z < def.zoom ? 'lejos' : `vista|${b.getWest().toFixed(2)}|${b.getSouth().toFixed(2)}|${b.getEast().toFixed(2)}|${b.getNorth().toFixed(2)}`);
      if (refClave[clave] === firma && (firma === 'lejos' || mapa.hasLayer(capaRef[clave]))) continue;
      refClave[clave] = firma;
      capaRef[clave].clearLayers();
      if (z < def.zoom) {
        if (mapa.hasLayer(capaRef[clave])) mapa.removeLayer(capaRef[clave]);
        continue;
      }
      const feats = [];
      for (const f of refDatos[clave]) {
        if (acr && f.acr !== acr) continue;
        if (!acr && !cruza(f.caja, b)) continue;
        feats.push({ type: 'Feature', properties: {}, geometry: f.geometry });
        if (feats.length >= def.tope) break;
      }
      if (feats.length) {
        capaRef[clave].addData({ type: 'FeatureCollection', features: feats });
        if (!mapa.hasLayer(capaRef[clave])) capaRef[clave].addTo(mapa);
      } else if (mapa.hasLayer(capaRef[clave])) {
        mapa.removeLayer(capaRef[clave]);
      }
    }
    pintarEtiquetasRef();
    if (mapa.hasLayer(capaAlertas)) capaAlertas.bringToFront();
    if (mapa.hasLayer(capaPuntos)) capaPuntos.bringToFront();
  }

  function engancharReferencia(id) {
    const el = $(id);
    const filtro = $(`f-${id}`);
    if (!el) return;
    el.onchange = () => {
      if (filtro) filtro.checked = el.checked;
      pintarReferencia();
    };
    if (filtro) filtro.onchange = () => { el.checked = filtro.checked; el.onchange(); };
  }
  ['c-exa', 'c-zon', 'c-sec'].forEach(engancharReferencia);
  mapa.on('moveend', () => { pintarReferencia(); });

  async function cargarLimitesOficiales() {
    if (capaLimites.getLayers().length) return;
    const [acr, zi] = await Promise.all([
      fetch('/limites/acr.geojson').then((r) => r.json()),
      fetch('/limites/zi.geojson').then((r) => r.json()),
    ]);
    capaLimites.addData(acr);
    capaLimites.addData(zi);
    capaLimites.bringToFront();
    const loreto = new Set(['ACR_AA', 'ZI_AA', 'ACR_ANPCH', 'ZI_ANPCH', 'ACR_CTT', 'ZI_CTT', 'ACR_MK', 'ZI_MK', 'ACR_MPA']);
    const foco = capaLimites.getLayers().filter((l) => loreto.has(l.feature.properties.codigo));
    if (!st.region && foco.length) mapa.fitBounds(L.featureGroup(foco).getBounds(), encuadre(40));
  }

  function dist2Segmento(p, a, b) {
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const l2 = dx * dx + dy * dy || 1e-18;
    let t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2;
    t = Math.max(0, Math.min(1, t));
    const x = a[0] + t * dx - p[0], y = a[1] + t * dy - p[1];
    return x * x + y * y;
  }

  /** Quita el zigzag de un píxel a otro. El trazo queda continuo, como un contorno dibujado. */
  function simplificarAnillo(anillo, tol) {
    if (!anillo || anillo.length < 6) return anillo;
    const tol2 = tol * tol;
    const cerrado = anillo[0][0] === anillo[anillo.length - 1][0] && anillo[0][1] === anillo[anillo.length - 1][1];
    const pts = cerrado ? anillo.slice(0, -1) : anillo.slice();
    if (pts.length < 4) return anillo;
    const recortar = (lista) => {
      const keep = new Uint8Array(lista.length);
      keep[0] = 1;
      keep[lista.length - 1] = 1;
      const pila = [[0, lista.length - 1]];
      while (pila.length) {
        const [a, b] = pila.pop();
        let max = 0, idx = -1;
        for (let i = a + 1; i < b; i++) {
          const d = dist2Segmento(lista[i], lista[a], lista[b]);
          if (d > max) { max = d; idx = i; }
        }
        if (idx > 0 && max > tol2) {
          keep[idx] = 1;
          pila.push([a, idx], [idx, b]);
        }
      }
      const out = [];
      for (let i = 0; i < lista.length; i++) if (keep[i]) out.push(lista[i]);
      return out;
    };
    let lejos = 1, mejor = 0;
    for (let i = 1; i < pts.length; i++) {
      const dx = pts[i][0] - pts[0][0], dy = pts[i][1] - pts[0][1];
      const d = dx * dx + dy * dy;
      if (d > mejor) { mejor = d; lejos = i; }
    }
    const ida = recortar(pts.slice(0, lejos + 1));
    const vuelta = recortar(pts.slice(lejos).concat([pts[0]]));
    const out = ida.slice(0, -1).concat(vuelta);
    return out.length >= 4 ? out : anillo;
  }

  function simplificarGeom(geom) {
    const tol = 0.00055;
    const anillos = (lista) => lista.map((a) => simplificarAnillo(a, tol));
    if (!geom) return geom;
    if (geom.type === 'Polygon') return { ...geom, coordinates: anillos(geom.coordinates) };
    if (geom.type === 'MultiPolygon') return { ...geom, coordinates: geom.coordinates.map(anillos) };
    return geom;
  }

  function cargarPropuesta() {
    return fetch('/limites/propuesta_loreto.geojson')
      .then((r) => (r.ok ? r.json() : null))
      .then((gj) => {
        if (!gj) return;
        gj.features.forEach((f) => { f.geometry = simplificarGeom(f.geometry); });
        capaPropuesta.addData(gj);
        ajustarPuntos();
      })
      .catch(() => {});
  }

  async function cargarLimitesRegion(region) {
    await cargarLimitesOficiales();
    const codigos = new Set(st.territorios
      .filter((t) => t.region === region)
      .flatMap((t) => [t.codigo, t.codigo.replace('ACR_', 'ZI_')]));
    const capas = capaLimites.getLayers().filter((l) => codigos.has(l.feature.properties.codigo));
    if (capas.length) mapa.flyToBounds(L.featureGroup(capas).getBounds(), encuadre(30));
    else if (capaLimites.getLayers().length) mapa.flyToBounds(capaLimites.getBounds(), encuadre(30));
  }

  function enfocarAcr() {
    capaLimites.setStyle(capaLimites.options.style);
    const capas = capaLimites.getLayers().filter((l) => l.feature.properties.codigo.endsWith(st.acr.replace('ACR_', '_')));
    if (capas.length) mapa.flyToBounds(L.featureGroup(capas).getBounds(), encuadre(30));
  }

  /* Panel de capas */
  $('capas-btn').onclick = () => $('capas-cuerpo').classList.toggle('oculto');
  $('c-alertas').onchange = (e) => {
    if ($('f-c-alertas')) $('f-c-alertas').checked = e.target.checked;
    ajustarPuntos();
  };
  $('c-poli').onchange = (e) => {
    if (e.target.checked) mapa.addLayer(capaAlertas);
    else mapa.removeLayer(capaAlertas);
    if ($('f-c-poli')) $('f-c-poli').checked = e.target.checked;
  };
  function leyendaEnVivo() {
    const prendido = Boolean(($('c-gfw') && $('c-gfw').checked) || ($('c-geob') && $('c-geob').checked));
    document.querySelectorAll('.ley-vivo').forEach((nodo) => { nodo.hidden = !prendido; });
  }
  $('c-geob').onchange = (e) => {
    document.querySelectorAll('.ley-geob').forEach((d) => (d.hidden = !e.target.checked));
    leyendaEnVivo();
    if ($('f-c-geob')) $('f-c-geob').checked = e.target.checked;
    if (e.target.checked) { geobosques.addTo(mapa); toast('GeoBosques 2026: magenta = última semana, azul = acumulado del año'); } else mapa.removeLayer(geobosques);
  };
  function acrsParaGfp() {
    if (st.modo === 'clasificar' && st.acr && String(st.acr).startsWith('ACR_')) return [st.acr];
    const uno = acrDeReferencia();
    if (uno) return [uno];
    if (st.region) return acrsDeRegion(st.region).map((t) => t.codigo);
    return st.territorios.filter((t) => t.tipo === 'ACR').map((t) => t.codigo);
  }
  let gfpN = 0;
  async function verCapaGfp(prender, avisar) {
    document.querySelectorAll('.ley-gfp').forEach((nodo) => { nodo.hidden = !prender; });
    if ($('c-gfp')) $('c-gfp').checked = prender;
    if ($('f-c-gfp')) $('f-c-gfp').checked = prender;
    if (!prender) {
      capaIa.clearLayers();
      if (mapa.hasLayer(capaIa)) mapa.removeLayer(capaIa);
      return;
    }
    const yo = ++gfpN;
    const acrs = acrsParaGfp();
    const feats = [];
    for (const acr of acrs) {
      try {
        const geo = await api(`/ia/candidatas?acr=${encodeURIComponent(acr)}`);
        (geo.features || []).forEach((f) => {
          if (f.properties?.estado !== 'descartada') feats.push(f);
        });
      } catch { /* un ACR sin lectura no apaga la capa */ }
      if (yo !== gfpN) return;
    }
    capaIa.clearLayers();
    if (feats.length) {
      capaIa.addData({ type: 'FeatureCollection', features: feats });
      if (!mapa.hasLayer(capaIa)) capaIa.addTo(mapa);
      capaIa.bringToFront();
    } else if (mapa.hasLayer(capaIa)) {
      mapa.removeLayer(capaIa);
    }
    if (avisar) {
      toast(feats.length
        ? `${feats.length} en Alertas GFP Subnacional. No suman al conteo de GeoBosques.`
        : 'Alertas GFP Subnacional queda en la leyenda. En este territorio todavía no hay polígonos.');
    }
  }
  if ($('c-gfp')) $('c-gfp').onchange = (e) => verCapaGfp(e.target.checked, true);
  mapa.createPane('gfw');
  mapa.getPane('gfw').style.zIndex = 250;
  mapa.getPane('gfw').style.pointerEvents = 'none';
  let anillosRecorte = null;
  function anillosParaRecorte() {
    if (anillosRecorte) return anillosRecorte;
    const salida = [];
    capaLimites.eachLayer((layer) => {
      const cod = layer.feature?.properties?.codigo || '';
      if (!cod.startsWith('ACR_') && !cod.startsWith('ZI_')) return;
      const geom = simplificarGeom(layer.feature.geometry);
      const partes = geom.type === 'Polygon' ? [geom.coordinates] : (geom.coordinates || []);
      partes.forEach((poly) => {
        const anillo = poly[0];
        if (anillo && anillo.length >= 4) salida.push(anillo);
      });
    });
    anillosRecorte = salida;
    return salida;
  }
  const GfwRecortada = L.TileLayer.extend({
    createTile(coords, done) {
      const tile = document.createElement('canvas');
      const size = this.getTileSize();
      tile.width = size.x;
      tile.height = size.y;
      const img = new Image();
      img.onload = () => {
        const ctx = tile.getContext('2d');
        const zoom = coords.z;
        const ox = coords.x * size.x;
        const oy = coords.y * size.y;
        anillosParaRecorte().forEach((anillo) => {
          const pts = anillo.map(([lon, lat]) => {
            const p = mapa.project([lat, lon], zoom);
            return [p.x - ox, p.y - oy];
          });
          let minx = Infinity, miny = Infinity, maxx = -Infinity, maxy = -Infinity;
          pts.forEach(([x, y]) => {
            if (x < minx) minx = x;
            if (y < miny) miny = y;
            if (x > maxx) maxx = x;
            if (y > maxy) maxy = y;
          });
          if (maxx < 0 || maxy < 0 || minx > size.x || miny > size.y) return;
          ctx.save();
          ctx.beginPath();
          pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
          ctx.closePath();
          ctx.clip();
          ctx.filter = 'saturate(2.4) contrast(1.35)';
          for (let vez = 0; vez < 8; vez += 1) ctx.drawImage(img, 0, 0, size.x, size.y);
          ctx.restore();
        });
        done(null, tile);
      };
      img.onerror = () => done(null, tile);
      img.src = this.getTileUrl(coords);
      return tile;
    },
  });
  const hoyGfw = new Date();
  const isoGfw = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const desdeGfw = `${hoyGfw.getFullYear()}-01-01`;
  const hastaGfw = isoGfw(hoyGfw);
  const gfw = new GfwRecortada(`https://tiles.globalforestwatch.org/gfw_integrated_alerts/latest/dynamic/{z}/{x}/{y}.png?render_type=true_color&start_date=${desdeGfw}&end_date=${hastaGfw}`, {
    pane: 'gfw',
    maxZoom: 18,
    opacity: 1,
    attribution: `GFW · alertas integradas de ${hoyGfw.getFullYear()}, enero a hoy`,
  });
  async function verGfw(prender) {
    document.querySelectorAll('.ley-gfw').forEach((nodo) => { nodo.hidden = !prender; });
    leyendaEnVivo();
    if (!prender) {
      if (mapa.hasLayer(gfw)) mapa.removeLayer(gfw);
      return;
    }
    await cargarLimitesOficiales();
    anillosParaRecorte();
    if (!mapa.hasLayer(gfw)) gfw.addTo(mapa);
    toast(`GFW: solo ${hoyGfw.getFullYear()}, de enero a hoy, dentro del ACR y la zona de influencia. No entra a la clasificación.`);
  }
  if ($('c-gfw')) $('c-gfw').onchange = (e) => {
    if ($('f-c-gfw')) $('f-c-gfw').checked = e.target.checked;
    verGfw(e.target.checked);
  };
  if ($('c-geob').checked) geobosques.addTo(mapa);
  $('c-limites').onchange = (e) => (e.target.checked ? mapa.addLayer(capaLimites) : mapa.removeLayer(capaLimites));
  if ($('c-propuesta')) $('c-propuesta').onchange = () => ajustarPuntos();
  document.querySelectorAll('input[name=base]').forEach((r) => (r.onchange = () => {
    mapa.removeLayer(base);
    base = bases[r.value].addTo(mapa);
    base.bringToBack();
    etiquetas.bringToFront();
    Object.entries(capaRef).forEach(([clave, capa]) => capa.setStyle(estiloRef(clave)));
  }));

  /* ====================================================== SINCRONIZACIÓN */
  async function sincronizacion() {
    try {
      const s = await api('/sincronizacion');
      const g = s.geobosques;
      $('sync').classList.add('ok');
      $('sync-titulo').textContent = g ? `GeoBosques: monitoreo del ${g.desde} al ${g.hasta}` : 'GeoBosques sin respuesta';
      $('sync-detalle').textContent = 'Actualización de alertas cada 15 días aprox.';
      $('acerca-semana').textContent = g ? `${g.desde} – ${g.hasta}` : '–';
      const b = $('badge-pend');
      b.textContent = s.alertas.por_clasificar;
      b.hidden = !s.alertas.por_clasificar;
    } catch (e) {
      $('sync-titulo').textContent = 'Sin conexión con el servicio';
    }
  }

  /* ====================================================== PASOS */
  function irPaso(n) {
    if (n > st.pasoMax) return;
    document.querySelectorAll('#modo-consulta .paso').forEach((d) => (d.hidden = +d.dataset.paso !== n));
    document.querySelectorAll('#pasos li').forEach((li) => {
      const p = +li.dataset.paso;
      li.classList.toggle('activo', p === n);
      li.classList.toggle('hecho', p < n && p <= st.pasoMax);
      li.classList.toggle('bloq', p > st.pasoMax);
    });
    document.querySelector('#modo-consulta .cuerpo').scrollTop = 0;
  }
  function desbloquear(n) { st.pasoMax = Math.max(st.pasoMax, n); irPaso(n); }
  document.querySelectorAll('#pasos li').forEach((li) => (li.onclick = () => irPaso(+li.dataset.paso)));

  /* ---------- Paso 1: filtros (periodo, tamaño, región, ACR) ---------- */
  const ym = (p) => p.anio * 12 + p.mes;
  const etiquetaMes = (p) => `${String(p.mes).padStart(2, '0')}/${p.anio}`;

  function acrsDeRegion(region) {
    return st.territorios.filter((t) => t.region === region && t.tipo === 'ACR');
  }

  function llenarRegiones() {
    const regiones = [...new Map(st.territorios.map((t) => [t.region, t.regionNombre])).entries()];
    $('f-region').innerHTML = regiones.map(([cod, nom]) => {
      const n = st.territorios.filter((t) => t.region === cod).reduce((s, t) => s + t.alertas, 0);
      return `<option value="${esc(cod)}">${esc(nom)} · ${num(n, 0)} alertas</option>`;
    }).join('');
  }

  function llenarAcrs() {
    const acrs = acrsDeRegion(st.region);
    const opts = [`<option value="todas">Todas las ACR de la región</option>`]
      .concat(acrs.map((t) => {
        const zi = st.territorios.find((z) => z.codigo === t.codigo.replace('ACR_', 'ZI_'));
        const total = t.alertas + (zi ? zi.alertas : 0);
        return `<option value="${esc(t.codigo)}">${esc(t.nombre)} · ${num(total, 0)}</option>`;
      }));
    $('f-acr').innerHTML = opts.join('');
  }

  function acrsElegidos() {
    if ($('f-acr').value === 'todas') return acrsDeRegion(st.region).map((t) => t.codigo);
    return $('f-acr').value ? [$('f-acr').value] : [];
  }

  function mesesElegidos() {
    if (!st.eje.length) return [];
    let a = +$('f-desde').value;
    let b = +$('f-hasta').value;
    if (a > b) [a, b] = [b, a];
    const desde = st.eje[a];
    const hasta = st.eje[b];
    if (!desde || !hasta) return [];
    const wanted = new Set();
    acrsElegidos().forEach((codigo) => {
      (st.periodosPorAcr[codigo] || []).forEach((p) => {
        if (ym(p) >= ym(desde) && ym(p) <= ym(hasta)) wanted.add(`${p.anio}-${p.mes}`);
      });
    });
    return [...wanted].map((k) => {
      const [anio, mes] = k.split('-').map(Number);
      return { anio, mes };
    }).sort((x, y) => ym(x) - ym(y));
  }

  let calAncla = null;

  function aniosDelEje() {
    return [...new Set(st.eje.map((p) => p.anio))].sort((x, y) => x - y);
  }

  function indiceMes(anio, mes) {
    return st.eje.findIndex((p) => p.anio === anio && p.mes === mes);
  }

  function mesConAlertas(anio, mes) {
    return acrsDeRegion(st.region).some((t) => (st.periodosPorAcr[t.codigo] || []).some((p) => p.anio === anio && p.mes === mes));
  }

  function pintarCalendario() {
    const box = $('f-cal-meses');
    if (!box) return;
    const anios = aniosDelEje();
    if (!anios.length) {
      box.innerHTML = '';
      if ($('f-anio-lbl')) $('f-anio-lbl').textContent = '—';
      return;
    }
    if (!anios.includes(st.calAnio)) st.calAnio = anios[anios.length - 1];
    $('f-anio-lbl').textContent = String(st.calAnio);
    $('f-anio-prev').disabled = st.calAnio <= anios[0];
    $('f-anio-next').disabled = st.calAnio >= anios[anios.length - 1];
    const a = st.eje[+$('f-desde').value];
    const b = st.eje[+$('f-hasta').value];
    const lo = a && b ? Math.min(ym(a), ym(b)) : null;
    const hi = a && b ? Math.max(ym(a), ym(b)) : null;
    box.innerHTML = MESES.map((nombre, i) => {
      const mes = i + 1;
      const cur = st.calAnio * 12 + mes;
      const dentro = lo != null && cur >= lo && cur <= hi;
      const extremo = dentro && (cur === lo || cur === hi);
      const vacio = mesConAlertas(st.calAnio, mes) ? '' : ' vacio';
      return `<button type="button" data-mes="${mes}" class="${dentro ? 'dentro' : ''}${extremo ? ' extremo' : ''}${vacio}">${nombre.slice(0, 3)}</button>`;
    }).join('');
  }

  function pintarEtiquetasPeriodo() {
    const a = st.eje[+$('f-desde').value];
    const b = st.eje[+$('f-hasta').value];
    if (a) $('f-desde-lbl').textContent = `${MESES[a.mes - 1]} ${a.anio}`;
    if (b) $('f-hasta-lbl').textContent = `${MESES[b.mes - 1]} ${b.anio}`;
    pintarCalendario();
  }

  function seleccionarAnio(anio) {
    const idxs = [];
    st.eje.forEach((p, i) => { if (p.anio === anio) idxs.push(i); });
    if (!idxs.length) return;
    st.calAnio = anio;
    calAncla = null;
    $('f-desde').value = String(idxs[0]);
    $('f-hasta').value = String(idxs[idxs.length - 1]);
    st.anio = anio;
    st.mes = 12;
    pintarEtiquetasPeriodo();
  }

  function armarEje() {
    const puntos = [];
    acrsDeRegion(st.region).forEach((t) => (st.periodosPorAcr[t.codigo] || []).forEach((p) => puntos.push(p)));
    if (!puntos.length) {
      st.eje = [];
      st.calAnio = null;
      pintarCalendario();
      return;
    }
    const anios = [...new Set(puntos.map((p) => p.anio))].sort((x, y) => x - y);
    const eje = [];
    anios.forEach((y) => { for (let m = 1; m <= 12; m += 1) eje.push({ anio: y, mes: m }); });
    st.eje = eje;
    const anioHoy = new Date().getFullYear();
    seleccionarAnio(anios.includes(anioHoy) ? anioHoy : anios[anios.length - 1]);
    const uno = $('f-acr').value !== 'todas' ? $('f-acr').value : acrsDeRegion(st.region)[0]?.codigo;
    st.periodos = st.periodosPorAcr[uno] || [];
  }

  async function cargarPeriodosRegion() {
    const acrs = acrsDeRegion(st.region);
    const listas = await Promise.all(acrs.map((t) => api(`/periodos?acr=${t.codigo}&ambito=${st.ambito}`).catch(() => [])));
    acrs.forEach((t, i) => { st.periodosPorAcr[t.codigo] = listas[i]; });
    armarEje();
  }

  function ordenarRango(a, b, pintar) {
    const sync = () => {
      if (+a.value > +b.value) {
        if (document.activeElement === a) b.value = a.value;
        else a.value = b.value;
      }
      pintar();
    };
    a.oninput = sync;
    b.oninput = sync;
  }

  function pintarHa() {
    $('f-ha-min-lbl').textContent = num(+$('f-ha-min').value, +$('f-ha-min').value % 1 ? 1 : 0);
    const alTope = +$('f-ha-max').value >= +$('f-ha-max').max;
    $('f-ha-max-lbl').textContent = alTope ? `${num(+$('f-ha-max').max, 0)}+` : num(+$('f-ha-max').value, +$('f-ha-max').value % 1 ? 1 : 0);
  }

  async function alCambiarRegion() {
    st.region = $('f-region').value;
    llenarAcrs();
    $('f-acr').value = 'todas';
    st.acr = null;
    await cargarLimitesRegion(st.region);
    await cargarPeriodosRegion();
    if ($('c-gfp')?.checked) verCapaGfp(true, false);
  }

  async function alCambiarAcr() {
    st.acr = $('f-acr').value === 'todas' ? null : $('f-acr').value;
    if (st.acr) enfocarAcr();
    else if (st.region) await cargarLimitesRegion(st.region);
    const uno = st.acr || acrsDeRegion(st.region)[0]?.codigo;
    st.periodos = st.periodosPorAcr[uno] || [];
    if ($('c-gfp')?.checked) verCapaGfp(true, false);
  }

  function filtroExtra() {
    const q = ($('f-texto').value || '').trim();
    const porCodigo = document.querySelector('input[name="f-por"]:checked')?.value !== 'territorio';
    if (porCodigo && q) return true;
    if (!$('mb-det').hidden) {
      if (+$('f-ha-min').value > 0 || +$('f-ha-max').value < +$('f-ha-max').max) return true;
      if ($('f-resultado').value !== 'todas') return true;
      if ($('f-estado').value !== 'todas') return true;
      if ($('f-causa').value) return true;
    }
    return false;
  }

  function pasaFiltro(f) {
    const p = f.properties;
    const q = ($('f-texto').value || '').trim().toUpperCase();
    const porCodigo = document.querySelector('input[name="f-por"]:checked')?.value !== 'territorio';
    if (porCodigo && q && !String(p.codigo).toUpperCase().includes(q)) return false;
    if (!$('mb-det').hidden) {
      const haMin = +$('f-ha-min').value;
      const haMax = +$('f-ha-max').value >= +$('f-ha-max').max ? Infinity : +$('f-ha-max').value;
      const s = +p.superficie_ha || 0;
      if (s < haMin || s > haMax) return false;
      const res = $('f-resultado').value;
      if (res !== 'todas' && clase(p) !== res) return false;
      const estado = $('f-estado').value;
      if (estado === 'pendiente' && p.estado !== 'pendiente') return false;
      if (estado === 'validada' && p.estado !== 'validada') return false;
      if (estado === 'constatada' && !p.con_foto) return false;
      const causa = $('f-causa').value;
      if (causa && String(p.causa_id) !== causa) return false;
    }
    return true;
  }

  async function traerAlertas(acrs, meses) {
    const pedidos = [];
    acrs.forEach((acr) => {
      const tiene = new Set((st.periodosPorAcr[acr] || []).map((p) => `${p.anio}-${p.mes}`));
      meses.forEach((p) => {
        if (tiene.has(`${p.anio}-${p.mes}`)) {
          pedidos.push(api(`/alertas?acr=${acr}&ambito=${st.ambito}&anio=${p.anio}&mes=${p.mes}`).catch(() => ({ features: [] })));
        }
      });
    });
    const geos = [];
    for (let i = 0; i < pedidos.length; i += 6) {
      geos.push(...await Promise.all(pedidos.slice(i, i + 6)));
    }
    const vistos = new Set();
    const features = [];
    geos.forEach((g) => (g.features || []).forEach((f) => {
      const id = f.properties?.codigo || f.id;
      if (vistos.has(id)) return;
      vistos.add(id);
      features.push(f);
    }));
    return features;
  }

  function tituloTerritorio() {
    if ($('f-acr').value === 'todas') {
      const nom = $('f-region').selectedOptions[0]?.textContent?.split('·')[0]?.trim() || '';
      return `Todas las ACR · ${nom}`;
    }
    const t = st.territorios.find((x) => x.codigo === $('f-acr').value);
    return t ? t.nombre : 'Alertas';
  }

  function tituloPeriodo(meses) {
    if (!meses.length) return '';
    const a = meses[0];
    const b = meses[meses.length - 1];
    if (a.anio === b.anio && a.mes === b.mes) return `${MESES[a.mes - 1]} ${a.anio}`;
    if (a.anio === b.anio) return `${MESES[a.mes - 1].slice(0, 3)}–${MESES[b.mes - 1].slice(0, 3)} ${a.anio}`;
    return `${etiquetaMes(a)} – ${etiquetaMes(b)}`;
  }

  let buscaN = 0;
  async function buscar() {
    const yo = ++buscaN;
    const btn = $('ir-2');
    const previo = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Buscando…';
    try {
      const acrs = acrsElegidos();
      const meses = mesesElegidos();
      if (!acrs.length || !meses.length) {
        toast('No hay alertas de GeoBosques en ese periodo');
        return;
      }
      await propuestasRedCargar();
      st.ambito = $('f-ambito').value;
      st.acr = acrs.length === 1 ? acrs[0] : acrs[0];
      st.anio = meses[meses.length - 1].anio;
      st.mes = meses[meses.length - 1].mes;
      st.periodos = st.periodosPorAcr[st.acr] || [];
      const extra = filtroExtra();
      if (acrs.length === 1 && meses.length === 1 && !extra) {
        await cargarResumen();
        if (yo !== buscaN) return;
      } else if (acrs.length === 1 && meses.length === 1) {
        await cargarResumen();
        if (yo !== buscaN) return;
        const features = (st.geo.features || []).filter(pasaFiltro);
        st.geo.features = features;
        pintarAgregado(features, meses);
        dibujarAlertas(features);
        renderLista();
      } else {
        const features = (await traerAlertas(acrs, meses)).filter(pasaFiltro);
        if (yo !== buscaN) return;
        st.geo = { type: 'FeatureCollection', features };
        st.filtro = 'todas';
        st.resumen = null;
        pintarAgregado(features, meses);
        dibujarAlertas(features);
        renderLista();
      }
      if (yo !== buscaN) return;
      if (capaAlertas.getLayers().length) mapa.flyToBounds(capaAlertas.getBounds(), { ...encuadre(40), maxZoom: 12 });
      desbloquear(2);
    } catch (e) {
      toast('No se pudo cargar las alertas');
    } finally {
      btn.disabled = false;
      btn.innerHTML = previo;
    }
  }

  function pintarAgregado(features, meses) {
    const lecturas = features.map((f) => lecturaDe(f.properties.codigo)).filter(Boolean);
    const porCausaRed = {};
    lecturas.forEach((p) => { porCausaRed[p.causa] = (porCausaRed[p.causa] || 0) + 1; });
    const top = Object.entries(porCausaRed).sort((x, y) => y[1] - x[1])[0];
    const fechas = features.map((f) => f.properties.fecha_imagen).filter(Boolean).sort();
    const ultima = fechas[fechas.length - 1];
    const dias = diasDesde(ultima);
    $('res-titulo').textContent = `${tituloTerritorio()} · ${tituloPeriodo(meses)}`;
    $('k-total').textContent = num(features.length, 0);
    $('k-total-var').textContent = `${meses.length} mes${meses.length === 1 ? '' : 'es'} del periodo`;
    $('k-total-var').className = '';
    $('k-valid').textContent = num(lecturas.length, 0);
    $('k-valid-sub').textContent = lecturas.length ? `de ${features.length} alertas en pantalla` : 'Sin lectura de la red en este periodo';
    $('k-antr').textContent = ultima ? fecha(ultima) : '–';
    $('k-antr-var').textContent = dias == null ? 'Sin fecha de imagen' : `${dias} días desde esa escena`;
    $('k-antr-var').className = '';
    $('k-nat').textContent = top ? top[0] : '–';
    $('k-nat-sub').textContent = top ? `en ${top[1]} alertas de este periodo` : 'La red no sugiere una causal aquí';
    const tot = features.length || 1;
    const claves = Object.keys(porCausaRed);
    $('barra-res').innerHTML = claves.length
      ? claves.map((k) => `<i style="width:${(porCausaRed[k] / tot) * 100}%;background:${colorCausa(k)}" title="${esc(k)}: ${porCausaRed[k]}"></i>`).join('')
      : '';
    $('leyenda-res').innerHTML = claves.length
      ? claves.map((k) => `<span>${esc(k)} <b>${porCausaRed[k]}</b></span>`).join('') + (features.length - lecturas.length ? `<span>Sin lectura <b>${features.length - lecturas.length}</b></span>` : '')
      : '<span>En este periodo la red no tiene lectura de estas alertas.</span>';
    pintarGraficoMeses();
    $('tarjeta-causas').hidden = true;
    pintarSeguimiento();
  }

  function pintarGraficoMeses() {
    $('graf-anio').textContent = st.anio;
    const porMes = Array(12).fill(0);
    const conMes = Array(12).fill(0);
    const codigos = $('f-acr').value === 'todas' ? acrsElegidos() : [st.acr];
    codigos.forEach((codigo) => {
      (st.periodosPorAcr[codigo] || []).filter((p) => p.anio === st.anio).forEach((p) => {
        porMes[p.mes - 1] += p.alertas;
        conMes[p.mes - 1] += p.constatadas || 0;
      });
    });
    const desde = st.eje[+$('f-desde').value];
    const hasta = st.eje[+$('f-hasta').value];
    const max = Math.max(1, ...porMes);
    let totalCon = 0;
    let total = 0;
    $('graf-meses').innerHTML = porMes.map((n, i) => {
      const cur = st.anio * 12 + (i + 1);
      const sel = desde && hasta && cur >= ym(desde) && cur <= ym(hasta);
      const con = Math.min(conMes[i], n);
      const sin = n - con;
      if (sel) { total += n; totalCon += con; }
      const alto = Math.max(2, Math.round((n / max) * 78));
      return `<div data-m="${i + 1}" class="${sel ? 'sel' : ''}" title="${MESES[i]}: ${n} alertas">
      <b>${n || ''}</b>
      <span class="pila" style="height:${n ? alto : 2}px">
        <i class="con" style="height:${n ? 100 : 0}%"></i>
      </span>${MESES[i].slice(0, 1)}</div>`;
    }).join('');
    $('graf-leyenda').innerHTML = `<span><i style="background:#00592F"></i>Alertas del periodo seleccionado <b>${total}</b></span>`;
    $('graf-meses').querySelectorAll('div').forEach((d) => (d.onclick = async () => {
      const m = +d.dataset.m;
      const idx = st.eje.findIndex((p) => p.anio === st.anio && p.mes === m);
      if (idx < 0) return;
      $('f-desde').value = String(idx);
      $('f-hasta').value = String(idx);
      st.calAnio = st.anio;
      calAncla = null;
      pintarEtiquetasPeriodo();
      await buscar();
    }));
  }

  function resetFiltros() {
    document.querySelector('input[name="f-por"][value="codigo"]').checked = true;
    $('f-texto').value = '';
    $('mb-modo').querySelector('[data-v="simple"]').click();
    $('f-ha-min').value = '0';
    $('f-ha-max').value = $('f-ha-max').max;
    $('f-resultado').value = 'todas';
    $('f-estado').value = 'todas';
    $('f-causa').value = '';
    $('f-orden').value = 'ha';
    $('f-ambito').value = 'ambos';
    st.ambito = 'ambos';
    pintarHa();
    if ($('f-region').options.length) {
      $('f-region').selectedIndex = 0;
      alCambiarRegion();
    }
  }

  $('mb-tabs').querySelectorAll('button').forEach((b) => (b.onclick = () => {
    $('mb-tabs').querySelectorAll('button').forEach((x) => x.classList.toggle('activo', x === b));
    $('mb-filtros').hidden = b.dataset.tab !== 'filtros';
    $('mb-capas').hidden = b.dataset.tab !== 'capas';
  }));
  $('mb-modo').querySelectorAll('button').forEach((b) => (b.onclick = () => {
    $('mb-modo').querySelectorAll('button').forEach((x) => x.classList.toggle('activo', x === b));
    $('mb-det').hidden = b.dataset.v !== 'detallado';
  }));
  ordenarRango($('f-ha-min'), $('f-ha-max'), pintarHa);
  $('f-cal-meses')?.addEventListener('click', (e) => {
    const btn = e.target.closest('button');
    if (!btn || st.calAnio == null) return;
    const idx = indiceMes(st.calAnio, +btn.dataset.mes);
    if (idx < 0) return;
    if (calAncla == null) {
      calAncla = idx;
      $('f-desde').value = String(idx);
      $('f-hasta').value = String(idx);
    } else {
      $('f-desde').value = String(Math.min(calAncla, idx));
      $('f-hasta').value = String(Math.max(calAncla, idx));
      calAncla = null;
    }
    pintarEtiquetasPeriodo();
  });
  $('f-anio-prev').onclick = () => {
    const anios = aniosDelEje();
    const i = anios.indexOf(st.calAnio);
    if (i > 0) seleccionarAnio(anios[i - 1]);
  };
  $('f-anio-next').onclick = () => {
    const anios = aniosDelEje();
    const i = anios.indexOf(st.calAnio);
    if (i >= 0 && i < anios.length - 1) seleccionarAnio(anios[i + 1]);
  };
  pintarHa();
  $('f-region').onchange = () => alCambiarRegion();
  $('f-acr').onchange = () => alCambiarAcr();
  $('f-ambito').onchange = async () => {
    st.ambito = $('f-ambito').value;
    await cargarPeriodosRegion();
  };
  $('f-lupa').onclick = () => buscar();
  $('f-texto').addEventListener('keydown', (e) => { if (e.key === 'Enter') buscar(); });
  $('f-reset').onclick = () => resetFiltros();
  $('ir-2').onclick = () => buscar();
  $('f-c-alertas').onchange = (e) => { $('c-alertas').checked = e.target.checked; $('c-alertas').onchange(e); };
  $('f-c-poli').onchange = (e) => { $('c-poli').checked = e.target.checked; $('c-poli').onchange(e); };
  if ($('f-c-propuesta')) $('f-c-propuesta').onchange = (e) => { $('c-propuesta').checked = e.target.checked; $('c-propuesta').onchange(); };
  $('f-c-geob').onchange = (e) => { $('c-geob').checked = e.target.checked; $('c-geob').onchange(e); };
  if ($('f-c-gfp')) $('f-c-gfp').onchange = (e) => { if ($('c-gfp')) { $('c-gfp').checked = e.target.checked; $('c-gfp').onchange(e); } };
  if ($('f-c-gfw')) $('f-c-gfw').onchange = (e) => { $('c-gfw').checked = e.target.checked; $('c-gfw').onchange(e); };
  $('f-c-limites').onchange = (e) => { $('c-limites').checked = e.target.checked; $('c-limites').onchange(e); };
  $('f-base').onchange = () => {
    const r = document.querySelector(`input[name=base][value="${$('f-base').value}"]`);
    if (r) { r.checked = true; r.onchange(); }
  };

  async function elegirRegion(region) {
    $('f-region').value = region;
    await alCambiarRegion();
  }

  async function elegirAcr(codigo) {
    $('f-acr').value = codigo;
    await alCambiarAcr();
  }

  /* ---------- Paso 2: resumen ---------- */
  function variacion(actual, anterior, unidad) {
    if (!anterior) return { txt: 'Sin datos el mes anterior', cls: '' };
    const d = actual - anterior;
    if (Math.abs(d) < 1e-9) return { txt: 'Igual que el mes anterior', cls: '' };
    const flecha = d > 0 ? '▲' : '▼';
    return { txt: `${flecha} ${unidad(Math.abs(d))} vs. mes anterior`, cls: d > 0 ? 'sube' : 'baja' };
  }

  async function cargarResumen() {
    const q = `acr=${st.acr}&ambito=${st.ambito}&anio=${st.anio}&mes=${st.mes}`;
    const [r, geo] = await Promise.all([api(`/resumen?${q}`, true), api(`/alertas?${q}`, true), propuestasRedCargar()]);
    st.resumen = r; st.geo = geo; st.filtro = 'todas';
    dibujarAlertas(geo.features);

    const t = st.territorios.find((x) => x.codigo === st.acr);
    $('res-titulo').textContent = `${t ? t.nombre : st.acr} · ${MESES[st.mes - 1]} ${st.anio}`;
    const a = r.actual, b = r.mesAnterior;
    $('k-total').textContent = num(a.alertasRecibidas, 0);
    const v1 = variacion(a.alertasRecibidas, b.alertasRecibidas, (x) => num(x, 0));
    $('k-total-var').textContent = v1.txt; $('k-total-var').className = v1.cls;
    const lecturas = geo.features.map((f) => lecturaDe(f.properties.codigo)).filter(Boolean);
    $('k-valid').textContent = num(lecturas.length, 0);
    $('k-valid-sub').textContent = lecturas.length ? `de ${geo.features.length} alertas en pantalla` : 'Sin lectura de la red en este periodo';
    const fechas = geo.features.map((f) => f.properties.fecha_imagen).filter(Boolean).sort();
    const ultima = fechas[fechas.length - 1];
    const dias = diasDesde(ultima);
    $('k-antr').textContent = ultima ? fecha(ultima) : '–';
    $('k-antr-var').textContent = dias == null ? 'Sin fecha de imagen' : `${dias} días desde esa escena`;
    $('k-antr-var').className = '';
    const porCausaRed = {};
    lecturas.forEach((p) => { porCausaRed[p.causa] = (porCausaRed[p.causa] || 0) + 1; });
    const top = Object.entries(porCausaRed).sort((x, y) => y[1] - x[1])[0];
    $('k-nat').textContent = top ? top[0] : '–';
    $('k-nat-sub').textContent = top ? `en ${top[1]} alertas de este periodo` : 'La red no sugiere una causal aquí';

    const tot = geo.features.length || 1;
    const claves = Object.keys(porCausaRed);
    $('barra-res').innerHTML = claves.length
      ? claves.map((k) => `<i style="width:${(porCausaRed[k] / tot) * 100}%;background:${colorCausa(k)}" title="${esc(k)}: ${porCausaRed[k]}"></i>`).join('')
      : '';
    $('leyenda-res').innerHTML = claves.length
      ? claves.map((k) => `<span>${esc(k)} <b>${porCausaRed[k]}</b></span>`).join('') + (geo.features.length - lecturas.length ? `<span>Sin lectura <b>${geo.features.length - lecturas.length}</b></span>` : '')
      : '<span>En este periodo la red no tiene lectura de estas alertas.</span>';

    pintarGraficoMeses();

    $('tarjeta-causas').hidden = true;
    renderLista();
    pintarSeguimiento();
  }

  $('ir-3').onclick = () => desbloquear(3);

  function ordenLista(x, y) {
    const orden = $('f-orden') ? $('f-orden').value : 'ha';
    if (orden === 'fecha') return String(y.properties.fecha_imagen || '').localeCompare(String(x.properties.fecha_imagen || ''));
    if (orden === 'codigo') return String(x.properties.codigo).localeCompare(String(y.properties.codigo));
    return y.properties.superficie_ha - x.properties.superficie_ha;
  }

  async function pintarSeguimiento() {
    await Promise.all([pintarLabor(), pintarEquipo()]);
  }

  async function pintarLabor() {
    if (!st.acr || !String(st.acr).startsWith('ACR_')) {
      $('labor').innerHTML = '<p class="ayuda">Elige un ACR para ver la labor del especialista.</p>';
      return;
    }
    let filas = [];
    try {
      filas = await api(`/labor?acr=${encodeURIComponent(st.acr)}&ambito=${st.ambito}&anio=${st.anio}&mes=${st.mes}`);
    } catch { filas = []; }
    $('labor').innerHTML = filas.length
      ? filas.map((f) => `<div class="labor-fila"><span>${esc(f.especialista)}</span><b>${f.clasificadas} clasificadas · ${f.constatadas} constatadas</b></div>`).join('')
      : '<p class="ayuda">En este mes todavía no hay clasificaciones guardadas.</p>';
  }

  async function pintarEquipo() {
    $('form-equipo').hidden = !ed.habilitada;
    if (!st.acr || !String(st.acr).startsWith('ACR_')) {
      $('equipo').innerHTML = '<p class="ayuda">Elige un ACR para ver a quién se le pide la fotointerpretación.</p>';
      return;
    }
    let gente = [];
    try { gente = await api(`/responsables?acr=${encodeURIComponent(st.acr)}`, true); } catch { gente = []; }
    $('equipo').innerHTML = gente.length
      ? gente.map((p) => `<div class="equipo-fila"><span>${esc(p.nombre)} · ${p.cargo ? esc(p.cargo) : 'sin cargo'}</span>${ed.habilitada ? `<button type="button" data-id="${p.id}" title="Quitar">×</button>` : ''}</div>`).join('')
      : '<p class="ayuda">Todavía no hay personas anotadas para este ACR.</p>';
    $('equipo').querySelectorAll('button[data-id]').forEach((b) => {
      b.onclick = async () => {
        const r = await fetch(`${API}/responsables/${b.dataset.id}`, { method: 'DELETE', headers: { 'X-XSRF-TOKEN': tokenCsrf() } });
        if (r.status === 401 || r.status === 403) { irAlLogin(); return; }
        if (!r.ok) { toast('No se pudo quitar'); return; }
        pintarEquipo();
      };
    });
  }

  function abrirComunicado() {
    const feats = (st.geo && st.geo.features) || [];
    const nuevas = feats.filter((f) => f.properties.estado === 'pendiente');
    const destinos = [...$('equipo').querySelectorAll('.equipo-fila span')].map((n) => n.textContent);
    const filas = nuevas.map((f) => {
      const p = f.properties;
      const coord = (p.lat != null && p.lon != null) ? `${p.lat}, ${p.lon}` : '';
      return `<tr><td>${esc(p.codigo)}</td><td>${fecha(p.fecha_imagen)}</td><td>${num(p.superficie_ha)} ha</td><td>${esc(coord)}</td></tr>`;
    }).join('');
    const w = window.open('', '_blank');
    if (!w) { toast('El navegador bloqueó el comunicado'); return; }
    w.document.write(`<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>Comunicado de alertas nuevas</title>
      <style>body{font-family:Georgia,serif;margin:36px;color:#1d2b20}h1{font-size:22px;color:#1b5e20;margin-bottom:4px}p{line-height:1.45}table{border-collapse:collapse;width:100%;margin-top:16px}td,th{border-bottom:1px solid #d7e0d4;padding:7px 6px;text-align:left;font-size:14px}th{color:#1b5e20}</style></head><body>
      <h1>Comunicado de alertas nuevas</h1>
      <p><b>${esc(tituloTerritorio())}</b>. Se solicita la fotointerpretación de estas alertas de deforestación.</p>
      <p>${destinos.length ? 'Para: ' + esc(destinos.join(' · ')) : 'Sin destinatarios anotados en el equipo del ACR.'}</p>
      ${nuevas.length ? `<table><thead><tr><th>Código</th><th>Fecha</th><th>Superficie</th><th>Coordenadas</th></tr></thead><tbody>${filas}</tbody></table>` : '<p>No hay alertas pendientes en el periodo que está en pantalla.</p>'}
      </body></html>`);
    w.document.close();
  }

  $('mostrar-todo').onclick = async () => {
    if (!st.eje.length) return;
    $('f-desde').value = '0';
    $('f-hasta').value = String(st.eje.length - 1);
    pintarEtiquetasPeriodo();
    await buscar();
  };
  $('btn-comunicado').onclick = () => abrirComunicado();
  $('form-equipo').onsubmit = async (e) => {
    e.preventDefault();
    if (!st.acr || !String(st.acr).startsWith('ACR_')) { toast('Elige un ACR'); return; }
    const r = await fetch(`${API}/responsables`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-XSRF-TOKEN': tokenCsrf() },
      body: JSON.stringify({ acr: st.acr, nombre: $('eq-nombre').value.trim(), cargo: $('eq-cargo').value.trim() }),
    });
    const j = await r.json().catch(() => ({}));
    if (r.status === 401 || r.status === 403) { irAlLogin(); return; }
    if (!r.ok) { toast(j.error || 'No se pudo agregar'); return; }
    $('eq-nombre').value = '';
    $('eq-cargo').value = '';
    pintarEquipo();
  };

  /* ---------- Paso 3: lista ---------- */
  function renderLista() {
    const feats = st.geo.features;
    const cuenta = { todas: feats.length };
    feats.forEach((f) => {
      const causa = lecturaDe(f.properties.codigo)?.causa || 'Sin lectura';
      cuenta[causa] = (cuenta[causa] || 0) + 1;
    });
    $('filtros-res').innerHTML = Object.keys(cuenta).map((k) =>
      `<button class="filtro ${st.filtro === k ? 'sel' : ''}" data-f="${esc(k)}">${k === 'todas' ? 'Todas' : esc(k)} · ${cuenta[k]}</button>`).join('');
    $('filtros-res').querySelectorAll('.filtro').forEach((b) => (b.onclick = () => { st.filtro = b.dataset.f; renderLista(); }));

    const lista = feats.filter((f) => {
      if (st.filtro === 'todas') return true;
      return (lecturaDe(f.properties.codigo)?.causa || 'Sin lectura') === st.filtro;
    }).sort(ordenLista);
    $('lista').innerHTML = lista.length ? lista.map((f) => {
      const p = f.properties;
      const red = lecturaDe(p.codigo);
      const mini = p.con_imagen ? `style="background-image:url('${API}/alertas/${p.codigo}/imagen/despues.png')"` : '';
      const chip = red
        ? `<span class="chip" style="--c:${colorCausa(red.causa)};margin-top:5px">${esc(red.causa)} · ${Math.round(Number(red.probabilidad) * 100)} %</span>`
        : '';
      return `<button class="item ${st.alerta === p.codigo ? 'sel' : ''}" data-c="${esc(p.codigo)}">
        <span class="miniatura" ${mini}>${p.con_imagen ? '' : '<i class="fas fa-satellite"></i>'}</span>
        <span><strong>${esc(p.codigo)}</strong><small>${fecha(p.fecha_imagen)} · ${p.ambito === 'ZI' ? 'Zona de Influencia' : 'ACR'}${p.con_imagen ? ' · con imagen' : ''}</small>
        ${chip}</span>
        <span class="ha">${num(p.superficie_ha)}<small>ha</small></span></button>`;
    }).join('') : '<div class="vacio"><i class="fas fa-leaf"></i>Sin alertas con este filtro</div>';
    $('lista').querySelectorAll('.item').forEach((b) => {
      b.onclick = () => verAlerta(b.dataset.c);
      b.onmouseenter = () => marcas.get(b.dataset.c)?.poli.setStyle({ weight: 3, color: '#fff' });
      b.onmouseleave = () => { const m = marcas.get(b.dataset.c); if (m) m.poli.setStyle(estiloAlerta(m.p, b.dataset.c === st.alerta)); };
    });
  }

  /* ---------- Paso 4: evidencia ---------- */
  // Polígono vigente dibujado sobre el recorte (extensión EPSG:3857) en un lienzo SVG de 1000 × 1000.
  function contornoSvg(geom, recorte) {
    if (!geom || !recorte) return '';
    const [x0, y0, x1, y1] = recorte;
    const poligonos = geom.type === 'Polygon' ? [geom.coordinates] : geom.coordinates;
    const d = poligonos.flat().map((anillo) => 'M' + anillo.map(([lon, lat]) => {
      const p = L.CRS.EPSG3857.project(L.latLng(lat, lon));
      return `${(((p.x - x0) / (x1 - x0)) * 1000).toFixed(1)},${(((y1 - p.y) / (y1 - y0)) * 1000).toFixed(1)}`;
    }).join('L') + 'Z').join('');
    return `<svg class="contorno" viewBox="0 0 1000 1000" preserveAspectRatio="none"><path d="${d}"/></svg>`;
  }

  let capaBusqueda = null;

  function quitarBusquedaMapa() {
    if (capaBusqueda) { mapa.removeLayer(capaBusqueda); capaBusqueda = null; }
  }

  function buscarSentinel(cont, codigo, sugerida) {
    const desde = cont.querySelector('.s2-desde');
    const hasta = cont.querySelector('.s2-hasta');
    const base = (sugerida || new Date().toISOString().slice(0, 10));
    const dia = new Date(`${base}T00:00:00`);
    const iso = (d) => d.toISOString().slice(0, 10);
    desde.value = iso(new Date(dia.getTime() - 45 * 86400000));
    hasta.value = iso(new Date(dia.getTime() + 20 * 86400000));
    const lista = cont.querySelector('.s2-lista');
    const vista = cont.querySelector('.s2-vista');
    cont.querySelector('.s2-buscar').onclick = async () => {
      lista.innerHTML = '<p class="vacio-mini">Buscando en Sentinel-2…</p>';
      vista.hidden = true;
      quitarBusquedaMapa();
      try {
        const r = await api(`/alertas/${codigo}/sentinel?desde=${desde.value}&hasta=${hasta.value}`);
        if (!r.escenas.length) {
          lista.innerHTML = `<p class="vacio-mini">${esc(r.nota || 'No hay escenas en esas fechas.')}</p>`;
          return;
        }
        lista.innerHTML = r.escenas.map((e) =>
          `<button type="button" class="s2-fecha" data-i="${esc(e.escenaId)}">${fecha(e.fecha)}<small>${num(e.nubes, 0)} % nubes</small></button>`).join('');
        lista.querySelectorAll('.s2-fecha').forEach((b) => {
          b.onclick = () => {
            const e = r.escenas.find((x) => x.escenaId === b.dataset.i);
            lista.querySelectorAll('.s2-fecha').forEach((x) => x.classList.toggle('activo', x === b));
            const src = e.recorte || e.miniatura;
            vista.hidden = false;
            vista.innerHTML = `<img alt="Sentinel-2 ${esc(e.fecha)}" src="${esc(src)}"><p>Sentinel-2 L2A · ${fecha(e.fecha)} · ${esc(e.escenaId)} · ${num(e.nubes, 0)} % nubes. Esta vista no reemplaza el par del reporte.</p>`;
            const img = vista.querySelector('img');
            img.onerror = () => {
              if (e.miniatura && !img.dataset.fallback) {
                img.dataset.fallback = '1';
                img.src = e.miniatura;
              }
            };
            quitarBusquedaMapa();
            if (e.recorte) {
              const bounds = L.latLngBounds([e.sur, e.oeste], [e.norte, e.este]);
              capaBusqueda = L.imageOverlay(e.recorte, bounds, { opacity: 0.92 }).addTo(mapa);
              if (!mapa.getBounds().intersects(bounds)) mapa.flyToBounds(bounds, encuadre(20));
              $('escena-fija').hidden = false;
              $('escena-fija').textContent = `Sentinel-2 L2A · ${fecha(e.fecha)} · ${e.escenaId}`;
            }
          };
        });
      } catch (e) {
        lista.innerHTML = '<p class="vacio-mini">No se pudo consultar el catálogo Sentinel-2.</p>';
      }
    };
  }

  function diaSiguiente(iso) {
    const d = new Date(`${(iso || '').slice(0, 10)}T00:00:00Z`);
    if (Number.isNaN(d.getTime())) return '';
    d.setUTCDate(d.getUTCDate() + 1);
    return d.toISOString().slice(0, 10);
  }

  /** Misma fecha reciente, combinación infrarrojo de onda corta. El suelo desnudo sale en magenta. */
  function urlSwir(recorte, fechaIso) {
    if (!recorte || recorte.length !== 4) return '';
    const [x0, y0, x1, y1] = recorte;
    const dia = (fechaIso || '').slice(0, 10);
    const hasta = diaSiguiente(dia);
    const where = dia && hasta
      ? `acquisitiondate >= timestamp '${dia} 00:00:00' AND acquisitiondate < timestamp '${hasta} 00:00:00'`
      : "cloudcover <= 0.3";
    const mosaic = encodeURIComponent(JSON.stringify({
      mosaicMethod: 'esriMosaicAttribute', sortField: 'acquisitiondate', sortValue: '2099/12/31',
      ascending: true, where,
    }));
    const render = encodeURIComponent(JSON.stringify({ rasterFunction: 'Short-wave Infrared' }));
    return 'https://sentinel.arcgis.com/arcgis/rest/services/Sentinel2/ImageServer/exportImage'
      + `?bbox=${x0},${y0},${x1},${y1}&bboxSR=3857&imageSR=3857&size=480,480`
      + `&format=jpgpng&f=image&mosaicRule=${mosaic}&renderingRule=${render}`;
  }

  function marcoImagen(rotulo, src, alt, geom, recorte) {
    return `<figure class="marco">
        <img src="${src}" alt="${esc(alt)}" loading="lazy">
        ${contornoSvg(geom, recorte)}
        <figcaption>${rotulo}</figcaption>
      </figure>`;
  }

  let verContorno = true;

  function aplicarContorno() {
    const comp = document.querySelector('#fotos-lienzo .comparador');
    if (comp) comp.classList.toggle('sin-contorno', !verContorno);
    document.querySelectorAll('#ev-comparador .trio, #cl-comparador .trio').forEach((t) => t.classList.toggle('sin-contorno', !verContorno));
    const btn = $('fotos-contorno');
    if (btn) btn.classList.toggle('activo', verContorno);
  }

  function htmlDeslizador(izqSrc, derSrc, rotIzq, rotDer, geom, recorte) {
    return `<div class="comparador" style="--pos:52%">
        <img src="${derSrc}" alt="">
        <img class="antes" src="${izqSrc}" alt="">
        ${contornoSvg(geom, recorte)}
        <span class="rot izq">${rotIzq}</span>
        <span class="rot der">${rotDer}</span>
        <span class="divisor"></span>
        <input type="range" min="0" max="100" value="52" aria-label="Deslizar entre antes y después">
      </div>`;
  }

  function abrirFotos(modoInicial, antes, despues, swir, geom, recorte) {
    if (!antes || !despues) return;
    const dlg = $('dlg-fotos');
    const caja = $('fotos-lienzo');
    let modo = modoInicial === 'swir' && swir ? 'swir' : 'rgb';
    const pintar = () => {
      const der = modo === 'swir' && swir ? swir : despues.imagen;
      const rotDer = modo === 'swir' ? 'SWIR<small>suelo desnudo</small>' : `DESPUÉS<small>${fecha(despues.fecha)}</small>`;
      caja.innerHTML = htmlDeslizador(antes.imagen, der, `ANTES<small>${fecha(antes.fecha)}</small>`, rotDer, geom, recorte);
      const comp = caja.querySelector('.comparador');
      const rango = caja.querySelector('input');
      rango.oninput = () => comp.style.setProperty('--pos', `${rango.value}%`);
      $('fotos-modo').querySelectorAll('button[data-m]').forEach((b) => b.classList.toggle('activo', b.dataset.m === modo));
      aplicarContorno();
    };
    $('fotos-swir').hidden = !swir;
    $('fotos-modo').onclick = (e) => {
      const b = e.target.closest('button[data-m]');
      if (!b || b.hidden) return;
      modo = b.dataset.m;
      pintar();
    };
    $('fotos-contorno').onclick = () => { verContorno = !verContorno; aplicarContorno(); };
    pintar();
    if (!dlg.open) dlg.showModal();
  }

  function sumarDiasIso(iso, dias) {
    const [y, m, d] = String(iso || '').slice(0, 10).split('-').map(Number);
    if (!y || !m || !d) return '';
    return new Date(Date.UTC(y, m - 1, d + dias)).toISOString().slice(0, 10);
  }

  function recorte3857(e) {
    if (!e || e.sur == null) return null;
    const sw = L.CRS.EPSG3857.project(L.latLng(e.sur, e.oeste));
    const ne = L.CRS.EPSG3857.project(L.latLng(e.norte, e.este));
    return [sw.x, sw.y, ne.x, ne.y];
  }

  /** Mismo recuadro cuadrado para el antes y el después, con margen alrededor del polígono. */
  function cajaComun(geom) {
    const coords = [];
    const caminar = (n) => {
      if (Array.isArray(n) && typeof n[0] === 'number') coords.push(n);
      else if (Array.isArray(n)) n.forEach(caminar);
    };
    caminar(geom?.coordinates);
    if (!coords.length) return null;
    let o = Infinity; let s = Infinity; let e = -Infinity; let n = -Infinity;
    coords.forEach(([lon, lat]) => {
      o = Math.min(o, lon); e = Math.max(e, lon); s = Math.min(s, lat); n = Math.max(n, lat);
    });
    const padLon = Math.max((e - o) * 0.6, 0.002);
    const padLat = Math.max((n - s) * 0.6, 0.002);
    o -= padLon; e += padLon; s -= padLat; n += padLat;
    const sw = L.CRS.EPSG3857.project(L.latLng(s, o));
    const ne = L.CRS.EPSG3857.project(L.latLng(n, e));
    const cx = (sw.x + ne.x) / 2;
    const cy = (sw.y + ne.y) / 2;
    const lado = Math.max(ne.x - sw.x, ne.y - sw.y);
    return [cx - lado / 2, cy - lado / 2, cx + lado / 2, cy + lado / 2];
  }

  function mismaCaja(a, b) {
    if (!a || !b || a.length !== 4 || b.length !== 4) return false;
    return a.every((v, i) => Math.abs(v - b[i]) < 2);
  }

  function urlDelPar(esc, caja) {
    const rec = esc?.recorte || '';
    const q = rec.indexOf('url=');
    if (!caja || q < 0) return rec;
    const cog = decodeURIComponent(rec.slice(q + 4));
    const sw = L.CRS.EPSG3857.unproject(L.point(caja[0], caja[1]));
    const ne = L.CRS.EPSG3857.unproject(L.point(caja[2], caja[3]));
    return `https://titiler.xyz/cog/bbox/${sw.lng},${sw.lat},${ne.lng},${ne.lat}.png?coord-crs=epsg:4326&width=512&height=512&url=${encodeURIComponent(cog)}`;
  }

  function elegirReferencia(lista, ancla, sentido) {
    const anclaMs = Date.parse(`${ancla}T00:00:00Z`);
    const con = (lista || []).filter((e) => e && e.fecha);
    const lado = con.filter((e) => {
      const delta = (Date.parse(`${e.fecha}T00:00:00Z`) - anclaMs) / 86400000;
      return sentido === 'antes' ? delta <= -8 : delta >= 0;
    });
    const pool0 = lado.length ? lado : con.filter((e) => {
      const delta = (Date.parse(`${e.fecha}T00:00:00Z`) - anclaMs) / 86400000;
      return sentido === 'antes' ? delta < 0 : delta >= 0;
    });
    const claras = pool0.filter((e) => Number(e.nubes) <= 30);
    const pool = (claras.length ? claras : pool0).slice();
    pool.sort((a, b) => {
      const ca = Number(a.nubes) <= 30 ? 0 : 1;
      const cb = Number(b.nubes) <= 30 ? 0 : 1;
      if (ca !== cb) return ca - cb;
      if (Math.abs(Number(a.nubes) - Number(b.nubes)) > 10) return Number(a.nubes) - Number(b.nubes);
      const da = Math.abs(Date.parse(`${a.fecha}T00:00:00Z`) - anclaMs);
      const db = Math.abs(Date.parse(`${b.fecha}T00:00:00Z`) - anclaMs);
      return da - db;
    });
    return pool[0] || null;
  }

  function ponerReferenciaMapa(esc, caja) {
    quitarBusquedaMapa();
    const src = urlDelPar(esc, caja);
    if (!src) return;
    if (!mapa.getPane('referencia')) {
      const pane = mapa.createPane('referencia');
      pane.style.zIndex = 340;
      pane.style.pointerEvents = 'none';
    }
    const sw = L.CRS.EPSG3857.unproject(L.point(caja[0], caja[1]));
    const ne = L.CRS.EPSG3857.unproject(L.point(caja[2], caja[3]));
    const bounds = L.latLngBounds(sw, ne);
    capaBusqueda = L.imageOverlay(src, bounds, { pane: 'referencia', opacity: 0.92, interactive: false }).addTo(mapa);
    if (!mapa.getBounds().intersects(bounds)) mapa.flyToBounds(bounds, { ...encuadre(24), maxZoom: 16 });
    const fija = $('escena-fija');
    if (fija) {
      fija.hidden = false;
      fija.textContent = `Referencia · después · ${fecha(esc.fecha)} · Sentinel-2`;
    }
  }

  async function referenciaAutomatica(cont, codigo, geom, dia) {
    const espera = cont.querySelector('.sin-imagen');
    const ancla = (dia || '').slice(0, 10);
    if (!ancla || !codigo) {
      if (espera) espera.innerHTML = '<i class="fas fa-cloud-sun"></i>Aún no hay un par guardado para el reporte. Puede buscar otra fecha abajo.';
      return;
    }
    const desdeAntes = sumarDiasIso(ancla, -120);
    const hastaAntes = sumarDiasIso(ancla, -1);
    const hoy = new Date().toISOString().slice(0, 10);
    const hastaPedido = sumarDiasIso(ancla, 60);
    const hastaDespues = hastaPedido < hoy ? hastaPedido : (hoy < ancla ? ancla : hoy);
    const cajaPx = cajaComun(geom);
    try {
      const [ra, rd] = await Promise.all([
        api(`/alertas/${codigo}/sentinel?desde=${desdeAntes}&hasta=${hastaAntes}&maxNubes=80`),
        api(`/alertas/${codigo}/sentinel?desde=${ancla}&hasta=${hastaDespues}&maxNubes=80`),
      ]);
      if (!cont.isConnected) return;
      const a = elegirReferencia(ra.escenas, ancla, 'antes');
      const b = elegirReferencia(rd.escenas, ancla, 'despues');
      if (!a && !b) {
        if (espera) espera.innerHTML = '<i class="fas fa-cloud-sun"></i>No hay escena Sentinel-2 en ese periodo. Puede buscar otra fecha abajo.';
        return;
      }
      const marco = (esc, rotulo) => marcoImagen(
        `${rotulo}<small>${fecha(esc.fecha)} · ${num(esc.nubes, 0)} % nubes</small>`,
        urlDelPar(esc, cajaPx),
        rotulo,
        geom,
        cajaPx,
      );
      const caja = document.createElement('div');
      caja.className = 'ref-auto';
      const notaClic = (a && b) ? ' Clic en una imagen para abrir el deslizador.' : '';
      caja.innerHTML = `<p class="sensor-nota">El antes y el después usan el mismo recuadro, centrado en el polígono. Se prefiere una escena con hasta 30 % de nubes; si no hay, entra la más despejada. Este par es el de la fotointerpretación.${notaClic}</p>
        <div class="trio trio-ref">
          ${a ? marco(a, 'ANTES') : '<div class="sin-imagen"><i class="fas fa-image"></i>Sin escena anterior en la ventana.</div>'}
          ${b ? marco(b, 'DESPUÉS') : '<div class="sin-imagen"><i class="fas fa-image"></i>Sin escena posterior en los 60 días siguientes.</div>'}
        </div>`;
      if (espera) espera.replaceWith(caja);
      if (a && b && cajaPx) {
        const antesRef = { imagen: urlDelPar(a, cajaPx), fecha: a.fecha, recorte: cajaPx };
        const despuesRef = { imagen: urlDelPar(b, cajaPx), fecha: b.fecha, recorte: cajaPx };
        const swir = urlSwir(cajaPx, b.fecha);
        caja.querySelectorAll('.marco').forEach((fig) => {
          fig.title = 'Abrir y deslizar';
          fig.style.cursor = 'pointer';
          fig.onclick = () => abrirFotos('rgb', antesRef, despuesRef, swir, geom, cajaPx);
        });
      }
      caja.querySelectorAll('img').forEach((img) => {
        const fig = img.closest('.marco');
        img.onerror = () => {
          if (fig) fig.innerHTML = '<p class="marco-fallo">La escena no se pudo abrir.</p>';
        };
      });
      if (b && cajaPx) ponerReferenciaMapa(b, cajaPx);
      const notaMapa = $('cl-mapa-nota');
      if (notaMapa && b) notaMapa.textContent = `La referencia de después (${fecha(b.fecha)}) está en el mapa, en el mismo recuadro que el antes.`;
    } catch (e) {
      if (espera && cont.isConnected) espera.innerHTML = '<i class="fas fa-cloud-sun"></i>No se pudo traer la referencia. Puede buscar otra fecha abajo.';
    }
  }

  function comparador(cont, escenas, geom, codigo, fechaDeteccion) {
    const antes = escenas.find((e) => e.momento === 'antes');
    const despues = escenas.find((e) => e.momento === 'despues');
    const parGuardado = antes && despues && mismaCaja(antes.recorte, despues.recorte);
    const sugerida = despues?.fecha || antes?.fecha || fechaDeteccion || '';
    const recorte = parGuardado ? despues.recorte : (despues?.recorte || antes?.recorte);
    const swir = urlSwir(recorte, despues?.fecha);
    const par = parGuardado ? `<div class="trio">
        ${marcoImagen(`ANTES<small>${fecha(antes.fecha)}</small>`, antes.imagen, 'Imagen antes', geom, antes.recorte || recorte)}
        ${marcoImagen(`DESPUÉS<small>${fecha(despues.fecha)}</small>`, despues.imagen, 'Imagen después', geom, despues.recorte || recorte)}
        ${swir ? marcoImagen('SWIR<small>suelo desnudo</small>', swir, 'Infrarrojo de onda corta', geom, recorte) : ''}
      </div>
      <p class="sensor-nota">Clic en una imagen para abrir el deslizador. El contorno naranja es la alerta. SWIR es la misma fecha reciente: el suelo sin bosque se ve magenta.</p>`
      : `<div class="sin-imagen"><i class="fas fa-spinner fa-spin"></i>Buscando una imagen de antes y una de después…</div>`;
    cont.innerHTML = `${par}
      <div class="busqueda-s2">
        <p class="sensor-nota">Buscar otro día en el catálogo Sentinel-2 L2A (Copernicus / Element84). Nubes de la escena completa, hasta 80 %.</p>
        <div class="busqueda-s2-fechas">
          <label>Desde <input class="s2-desde" type="date"></label>
          <label>Hasta <input class="s2-hasta" type="date"></label>
          <button type="button" class="btn-sec s2-buscar">Buscar</button>
        </div>
        <div class="s2-lista"></div>
        <div class="s2-vista" hidden></div>
      </div>`;
    cont.querySelectorAll('.marco').forEach((fig) => {
      const alt = fig.querySelector('img')?.alt || '';
      fig.title = 'Abrir y deslizar';
      fig.onclick = () => abrirFotos(alt.includes('onda corta') ? 'swir' : 'rgb', antes, despues, swir, geom, recorte);
    });
    aplicarContorno();
    cont.querySelectorAll('.marco img').forEach((img) => {
      if (!img.alt.includes('onda corta')) return;
      img.onerror = () => {
        const fig = img.closest('.marco');
        if (fig) fig.innerHTML = '<p class="marco-fallo">SWIR no disponible para esta fecha.</p>';
      };
    });
    if (codigo) buscarSentinel(cont, codigo, sugerida);
    if (codigo && !parGuardado) referenciaAutomatica(cont, codigo, geom, fechaDeteccion || sugerida);
  }

  let propuestasRed = null;
  const ia = { activo: false, cache: {}, candidatas: null, capa: null };
  async function propuestasRedCargar() {
    if (propuestasRed) return propuestasRed;
    try {
      const r = await fetch('/propuestas.json', { cache: 'no-store' });
      propuestasRed = r.ok ? await r.json() : {};
    } catch { propuestasRed = {}; }
    return propuestasRed;
  }
  async function iaEstado() {
    try {
      const r = await fetch(`${API}/ia/estado`, { cache: 'no-store' });
      if (r.status === 401) { ia.activo = false; return ia; }
      const d = await r.json();
      ia.activo = !!d.activo;
    } catch { ia.activo = false; }
    const tray = $('cl-ia-tray');
    if (tray) tray.hidden = !ia.activo;
    return ia;
  }
  async function pintarIa(id, codigo) {
    const box = $(id);
    if (!box) return;
    if (!ia.activo) { box.hidden = true; return; }
    box.hidden = false;
    const txt = box.querySelector('b');
    const nota = box.querySelector('small');
    if (txt) txt.textContent = 'Leyendo el par Sentinel…';
    try {
      if (!ia.cache[codigo]) ia.cache[codigo] = await api(`/alertas/${codigo}/ia`);
      const s = ia.cache[codigo];
      if (txt) {
        txt.textContent = s.causa_probable
          ? `${s.clase} · ${s.causa_probable} · ${s.nivel} · ${s.confianza} %`
          : `${s.clase} · ${s.nivel} · ${s.confianza} %`;
      }
      if (nota) {
        const avisos = (s.advertencias || []).join(' ');
        nota.textContent = (s.calibrado ? 'Calibrada con el histórico validado. ' : 'Heurística (aún sin calibrar). ')
          + (avisos || 'No reemplaza la decisión del especialista.');
      }
    } catch (e) {
      if (txt) txt.textContent = 'Sin lectura del motor IA';
      if (nota) nota.textContent = e.message || 'El motor no respondió para esta alerta.';
    }
  }
  function pintarPropuesta(id, codigo) {
    const box = $(id);
    const p = propuestasRed && propuestasRed[codigo];
    if (!box) return;
    box.hidden = false;
    const txt = box.querySelector('b');
    const nota = box.querySelector('small');
    if (txt) {
      if (p) {
        const pct = Math.round(Number(p.probabilidad) * 100);
        txt.textContent = `${p.causa} · ${p.confiabilidad} · ${pct} %`;
      } else {
        txt.textContent = 'Sin lectura de la red';
      }
    }
    if (nota && id === 'ev-red') {
      nota.textContent = p
        ? 'Lectura automática del recorte Sentinel. No reemplaza la clasificación del especialista.'
        : 'Esta alerta no tiene recorte evaluado. La red no inventa una causa.';
    }
    if (id !== 'cl-red') return;
    const etiqueta = box.querySelector('span');
    if (etiqueta) etiqueta.textContent = st.cl.desdeRed ? 'La red ya la marcó' : 'Propuesta de la red';
    if (nota) {
      nota.textContent = !p
        ? 'Esta alerta no tiene recorte evaluado. La red no inventa una causa.'
        : (st.cl.desdeRed
          ? 'Esa lectura quedó marcada abajo. El polígono se corrige en el mapa: vértices, mover o eliminar vector.'
          : 'Sugerencia para esta alerta. Guardar sigue siendo la decisión del especialista.');
    }
  }

  function prepararSugerencia(codigo) {
    const box = $('ev-sugerir');
    if (!box) return;
    const p = propuestasRed && propuestasRed[codigo];
    const causas = st.catalogos && st.catalogos.causas;
    const err = $('ev-sug-err');
    const ok = $('ev-sug-ok');
    if (err) err.hidden = true;
    if (ok) ok.hidden = true;
    if ($('ev-sug-nota')) $('ev-sug-nota').value = '';
    if (!p || !causas) { box.hidden = true; return; }
    box.hidden = false;
    box.dataset.codigo = codigo;
    box.dataset.modelo = p.causa;
    const pct = Math.round(Number(p.probabilidad) * 100);
    $('ev-sug-ayuda').textContent = `La red sugiere ${p.causa} (${p.confiabilidad}, ${pct} % en esta alerta). Si crees que es otra, la sugerencia queda registrada y no cambia la alerta.`;
    $('ev-sug-causa').innerHTML = '<option value="">Elige una causal</option>' + causas
      .filter((c) => c.id !== p.causa_id)
      .map((c) => `<option value="${c.id}">${esc(c.nombre)}</option>`).join('');
  }

  const formSug = $('ev-sug-form');
  if (formSug) formSug.onsubmit = async (e) => {
    e.preventDefault();
    const box = $('ev-sugerir');
    const err = $('ev-sug-err');
    const ok = $('ev-sug-ok');
    err.hidden = true;
    ok.hidden = true;
    const causaId = Number($('ev-sug-causa').value);
    if (!causaId || !box.dataset.codigo) return;
    try {
      const r = await fetch('/api/atd/opiniones', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          codigo: box.dataset.codigo,
          causaId,
          causaModelo: box.dataset.modelo,
          nota: $('ev-sug-nota').value.trim(),
          empresa: $('ev-sug-empresa').value,
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        err.textContent = data.error || 'No se pudo enviar.';
        err.hidden = false;
        return;
      }
      ok.hidden = false;
    } catch {
      err.textContent = 'No se pudo enviar.';
      err.hidden = false;
    }
  };
  const btnCompartir = $('ev-compartir');
  if (btnCompartir) btnCompartir.onclick = async () => {
    const codigo = $('ev-sugerir')?.dataset.codigo;
    if (!codigo) return;
    const url = `${location.origin}${location.pathname}?alerta=${encodeURIComponent(codigo)}`;
    try {
      await navigator.clipboard.writeText(url);
      btnCompartir.textContent = 'Enlace copiado';
    } catch {
      btnCompartir.textContent = url;
    }
  };

  function lecturaRed(codigo) {
    const p = propuestasRed && propuestasRed[codigo];
    if (!p) return null;
    const falsa = p.causa_id === 99 || p.causa === 'Falsa alerta';
    const natural = p.causa_id === 14 || p.causa === 'Natural';
    return {
      resultado: falsa ? 'falsa' : (natural ? 'natural' : 'antropica'),
      causa: falsa || natural ? null : p.causa_id,
      conf: p.confiabilidad === 'Bajo' ? 2 : 1,
      causaNombre: p.causa,
    };
  }

  function ficha(d, escenas) {
    const antes = escenas.find((e) => e.momento === 'antes');
    const despues = escenas.find((e) => e.momento === 'despues');
    const filas = [
      ['Superficie', ha(d.superficie_ha)], ['Fecha de detección', fecha(d.fecha_imagen)],
      ['Ámbito', d.ambito === 'ZI' ? 'Zona de Influencia' : 'Dentro del ACR'], ['Zonificación', d.zonificacion],
      ['Causal', d.causa], ['Confiabilidad', d.confiabilidad], ['Tipo de bosque', d.tipo_bosque], ['Sector', d.sector],
      ['Coordenadas UTM', utmDe(d.lat, d.lon)], ['Fuente de detección', d.fuente],
      ['Escena antes', antes?.escenaId], ['Escena después', despues?.escenaId],
    ].filter(([k, v]) => v !== null && v !== undefined && v !== '' && k !== 'Causal' && k !== 'Confiabilidad');
    return filas.map(([k, v]) => `<div><span>${k}</span><b>${esc(v)}</b></div>`).join('');
  }

  async function verAlerta(codigo, fresco = false) {
    if (st.modo !== 'consulta') return;
    if (ed.capa) terminarEdicion();
    st.alerta = codigo;
    const [det, escenas] = await Promise.all([api(`/alertas/${codigo}`, fresco), api(`/alertas/${codigo}/evidencia`)]);
    const d = det.properties;
    st.detalle = d; st.escenas = escenas; st.geomDetalle = det.geometry;
    $('ev-codigo').textContent = d.codigo_reporte || d.codigo;
    $('ev-sub').textContent = `${d.codigo_reporte ? d.codigo + ' · ' : ''}${d.acr_nombre} · ${d.region}`;
    if ($('ev-chip')) $('ev-chip').hidden = true;
    await propuestasRedCargar();
    const red = lecturaDe(codigo);
    const dias = diasDesde(d.fecha_imagen);
    if ($('ev-modelo-txt')) {
      $('ev-modelo-txt').textContent = red
        ? `${red.causa} · ${red.confiabilidad} · ${Math.round(Number(red.probabilidad) * 100)} %`
        : 'Sin lectura de la red para esta alerta';
      $('ev-modelo-nota').textContent = red
        ? `Lectura de esta alerta, sobre la imagen del ${fecha(d.fecha_imagen)}${dias == null ? '' : ` (${dias} días desde esa escena)`}. No decide la alerta.`
        : 'Esta alerta no tiene recorte evaluado. La red no inventa una causa.';
    }
    const decision = decisionGestor(red && red.causa, dias);
    if ($('ev-decide-titulo')) $('ev-decide-titulo').textContent = decision.titulo;
    if ($('ev-decide-que')) $('ev-decide-que').textContent = decision.que;
    comparador($('ev-comparador'), escenas, det.geometry, codigo, d.fecha_imagen);
    const hayRecorte = escenas.some((e) => e.recorte);
    $('ev-escena').hidden = !hayRecorte;
    const visor = $('escena-visor');
    if (visor) visor.hidden = !hayRecorte;
    const nota = $('escena-visor-nota');
    if (nota) nota.textContent = notaPar(escenas, d.fecha_imagen);
    verEscena(escenas.some((e) => e.momento === 'despues' && e.recorte) ? 'despues' : '');
    $('ev-ficha').innerHTML = ficha(d, escenas);
    ponerUtmFoto(d.lat, d.lon, 'Centro de la alerta, en UTM. Si la foto trae ubicación, se reemplaza.');
    pintarPropuesta('ev-red', codigo);
    prepararSugerencia(codigo);
    await iaEstado();
    pintarIa('ev-ia', codigo);
    cargarFotos(codigo);
    const concl = d.estado === 'pendiente' ? '' : (d.conclusion || '');
    $('ev-conclusion').hidden = !concl;
    $('ev-conclusion').textContent = concl || '';
    resaltar(codigo);
    renderLista();
    pintarBotonEditar();
    desbloquear(4);
  }
  $('ev-volver').onclick = () => {
    if (ed.capa) terminarEdicion();
    verEscena('');
    if ($('escena-visor')) $('escena-visor').hidden = true;
    irPaso(3);
  };

  async function pintarEquipoConst(codigo, hayCampo) {
    const caja = $('ev-equipo-const');
    if (!caja) return;
    if (!hayCampo) {
      caja.innerHTML = '';
      return;
    }
    const acr = st.detalle?.acr || st.acr;
    if (!acr) {
      caja.innerHTML = '<p class="ayuda">Hay constatación, pero esta alerta no trae el código del ACR para mostrar el equipo.</p>';
      return;
    }
    let gente = [];
    try { gente = await api(`/responsables?acr=${encodeURIComponent(acr)}`, true); } catch { gente = []; }
    caja.innerHTML = gente.length
      ? `<p class="ayuda">Equipo del ACR</p>` + gente.map((p) => `<div class="equipo-fila"><span>${esc(p.nombre)} · ${p.cargo ? esc(p.cargo) : 'sin cargo'}</span></div>`).join('')
      : '<p class="ayuda">Hay constatación y el ACR todavía no tiene personas anotadas en el equipo.</p>';
  }

  async function pintarVideos(codigo) {
    const caja = $('ev-videos');
    if (!caja) return;
    let videos = [];
    try { videos = await api(`/alertas/${codigo}/video`, true); } catch { videos = []; }
    caja.innerHTML = videos.length ? videos.map((v) => `<figure><video controls src="${esc(v.url)}"></video><figcaption>${esc(v.nota || 'Video de campo')}</figcaption></figure>`).join('') : '';
  }

  /* ---------- Escena Sentinel-2 exacta sobre el mapa ---------- */
  mapa.createPane('escena').style.zIndex = 350;
  let capaEscena = null;
  function notaPar(escenas, fechaDet) {
    const antes = (escenas || []).find((e) => e.momento === 'antes' && e.recorte);
    const despues = (escenas || []).find((e) => e.momento === 'despues' && e.recorte);
    if (!antes || !despues) return 'Falta una de las dos escenas. Antes es el territorio de referencia y después es la detección o una fecha posterior.';
    const fa = String(antes.fecha || '');
    const fd = String(despues.fecha || '');
    const det = String(fechaDet || '');
    if (det && fa && fd && !(fa < det && fd >= det.slice(0, 10))) {
      return 'Este par no deja la fecha de detección entre el antes y el después. El cambio de bosque puede no verse.';
    }
    return 'Antes: territorio de referencia, anterior a la detección. Después: el mismo lugar en la detección o en una fecha posterior.';
  }

  function verEscena(momento, acercar) {
    if (capaEscena) { mapa.removeLayer(capaEscena); capaEscena = null; }
    document.querySelectorAll('#ev-escena-sel button, #escena-visor-sel button').forEach((b) => b.classList.toggle('activo', b.dataset.v === momento));
    const e = (st.escenas || []).find((x) => x.momento === momento);
    const fija = $('escena-fija');
    if (!e || !e.recorte) { fija.hidden = true; return null; }
    const [x0, y0, x1, y1] = e.recorte;
    const limites = L.latLngBounds(L.CRS.EPSG3857.unproject(L.point(x0, y0)), L.CRS.EPSG3857.unproject(L.point(x1, y1)));
    capaEscena = L.imageOverlay(e.imagen, limites, { pane: 'escena', interactive: false }).addTo(mapa);
    if (acercar || !mapa.getBounds().contains(limites)) mapa.flyToBounds(limites, { ...encuadre(24), maxZoom: 17 });
    fija.hidden = false;
    fija.textContent = `Sentinel-2 L2A · ${momento === 'antes' ? 'antes' : 'después'} · ${fecha(e.fecha)} · ${e.escenaId}`;
    return limites;
  }
  document.querySelectorAll('#ev-escena-sel button, #escena-visor-sel button').forEach((b) => (b.onclick = () => verEscena(b.dataset.v, true)));

  /* ---------- Edición del polígono ---------- */
  const ed = { habilitada: false, dibuja: false, capa: null, codigo: null, herr: 'vertices', redibujando: false };
  api('/sesion', true).then((s) => {
    // La bienvenida no pide contraseña. Clasificar, el polígono y guardar siguen abiertos.
    const editor = true;
    ed.habilitada = editor;
    ed.dibuja = editor;
    document.querySelector('.rail-btn[data-modo="clasificar"]').hidden = false;
    const rol = $('cl-rol');
    if (rol) rol.hidden = true;
    $('btn-entrar').hidden = true;
    $('rail-usuario').hidden = !s.ingresado;
    if (s.ingresado) {
      $('usr-inicial').textContent = (s.usuario || '?').charAt(0);
      $('usr-nombre').textContent = s.usuario;
      $('rail-usuario').title = `${s.usuario} · ${editor ? 'editor' : 'consulta'}`;
    }
    if (st.alerta && $('ed-panel').hidden) pintarBotonEditar();
    if (ed.dibuja && st.modo === 'clasificar' && !$('cl-form').hidden && !ed.capa && st.alerta) editar();
    if (st.alerta) cargarFotos(st.alerta);
  }).catch(() => {});

  async function cargarFotos(codigo) {
    let fotos = [];
    try { fotos = await api(`/alertas/${codigo}/foto`, true); } catch { fotos = []; }
    const box = $('ev-fotos');
    box.innerHTML = fotos.length ? fotos.map((f) => {
      const coord = utmDe(f.lat, f.lon) || 'Sin coordenadas';
      const quien = [f.autor, f.cargo].filter(Boolean).join(' · ');
      return `<figure>
        <img src="${f.url}" alt="Foto de constatación de ${esc(codigo)}">
        <figcaption>${quien ? `<b>${esc(quien)}</b>` : ''}${esc(f.nota || 'Sin descripción')} · ${esc(coord)}${f.tomada ? ' · ' + esc(f.tomada) : ''}</figcaption>
        ${ed.habilitada ? `<button type="button" class="btn-sec foto-borrar" data-id="${f.id}">Quitar</button>` : ''}
      </figure>`;
    }).join('') : '<p class="ayuda">Todavía no hay foto de constatación en esta alerta.</p>';
    box.querySelectorAll('.foto-borrar').forEach((b) => {
      b.onclick = async () => {
        const r = await fetch(`${API}/alertas/${codigo}/foto/${b.dataset.id}`, {
          method: 'DELETE',
          headers: { 'X-XSRF-TOKEN': tokenCsrf() },
        });
        if (r.status === 401 || r.status === 403) { irAlLogin(); return; }
        if (!r.ok) { toast('No se pudo quitar la foto'); return; }
        cargarFotos(codigo);
      };
    });
    $('form-foto').hidden = !ed.habilitada || fotos.length >= 6;
    $('foto-entrar').hidden = ed.habilitada;
    pintarVideos(codigo);
    pintarEquipoConst(codigo, fotos.length > 0);
    let celda = document.getElementById('ev-ficha-foto');
    if (!celda && $('ev-ficha').children.length) {
      $('ev-ficha').insertAdjacentHTML('beforeend', '<div id="ev-ficha-foto"><span>Validación de campo</span><b></b></div>');
      celda = document.getElementById('ev-ficha-foto');
    }
    if (celda) celda.querySelector('b').textContent = fotos.length
      ? `${fotos.length} foto${fotos.length === 1 ? '' : 's'} de constatación`
      : 'Sin constatación';
    marcarFoto(codigo, fotos.length > 0);
  }

  function marcarFoto(codigo, tiene) {
    const f = (st.geo?.features || []).find((x) => x.properties.codigo === codigo);
    if (!f || !!f.properties.con_foto === tiene) return;
    f.properties.con_foto = tiene;
    renderLista();
  }

  $('foto-archivo')?.addEventListener('change', async () => {
    const archivo = $('foto-archivo').files[0];
    if (!archivo) return;
    try {
      const gps = await gpsDeArchivo(archivo);
      if (!gps) {
        if ($('foto-utm-nota')) $('foto-utm-nota').textContent = 'Esta foto no trae ubicación. Quedó el centro de la alerta; puedes corregir el este y el norte.';
        return;
      }
      ponerUtmFoto(gps.lat, gps.lon, 'Ubicación leída de la foto, en UTM.');
    } catch {
      if ($('foto-utm-nota')) $('foto-utm-nota').textContent = 'No se pudo leer la ubicación de la foto.';
    }
  });

  $('form-foto').onsubmit = async (e) => {
    e.preventDefault();
    const archivo = $('foto-archivo').files[0];
    if (!archivo || !st.alerta) return;
    const zona = $('foto-zona').value.trim();
    const este = $('foto-este').value.trim();
    const norte = $('foto-norte').value.trim();
    const geo = (zona || este || norte) ? geoDeUtm(zona, este, norte) : null;
    if ((zona || este || norte) && !geo) {
      toast('Revisa la zona, el este y el norte');
      return;
    }
    const fd = new FormData();
    fd.append('foto', archivo);
    fd.append('nombre', $('foto-nombre').value.trim());
    fd.append('cargo', $('foto-cargo').value.trim());
    fd.append('nota', $('foto-nota').value.trim());
    fd.append('lat', geo ? String(geo.lat) : '');
    fd.append('lon', geo ? String(geo.lon) : '');
    const video = $('foto-video')?.files?.[0];
    if (video) fd.append('video', video);
    const r = await fetch(`${API}/alertas/${st.alerta}/foto`, {
      method: 'POST',
      headers: { 'X-XSRF-TOKEN': tokenCsrf() },
      body: fd,
    });
    const j = await r.json().catch(() => ({}));
    if (r.status === 401 || r.status === 403) { irAlLogin(); return; }
    if (!r.ok) { toast(j.error || 'No se pudo subir la foto'); return; }
    $('foto-archivo').value = '';
    if ($('foto-video')) $('foto-video').value = '';
    $('foto-nota').value = '';
    toast('Constatación guardada en la alerta');
    marcarFoto(st.alerta, true);
    cargarFotos(st.alerta);
  };
  $('btn-entrar').onclick = () => irAlLogin();
  $('form-salir').onsubmit = () => { $('salir-csrf').value = tokenCsrf(); };

  function anilloHa(anillo) {
    const R = 6378137, rad = Math.PI / 180;
    let a = 0;
    for (let i = 0; i < anillo.length; i++) {
      const p1 = anillo[i], p2 = anillo[(i + 1) % anillo.length];
      a += (p2.lng - p1.lng) * rad * (2 + Math.sin(p1.lat * rad) + Math.sin(p2.lat * rad));
    }
    return Math.abs((a * R * R) / 2) / 10000;
  }
  function areaHa(ll) {
    if (ll[0] instanceof L.LatLng) return anilloHa(ll);
    if (ll[0][0] instanceof L.LatLng) return ll.reduce((s, anillo, i) => s + (i ? -anilloHa(anillo) : anilloHa(anillo)), 0);
    return ll.reduce((s, p) => s + areaHa(p), 0);
  }
  function actualizarArea() {
    if (!ed.capa) return;
    $('ed-ha').textContent = ha(areaHa(ed.capa.getLatLngs()));
  }

  function aplicarHerramienta() {
    const pm = ed.capa.pm;
    pm.disable();
    pm.disableLayerDrag();
    if (pm.rotateEnabled()) pm.disableRotate();
    if (ed.herr === 'vertices') pm.enable({ allowSelfIntersection: false, snappable: false });
    else if (ed.herr === 'mover') pm.enableLayerDrag();
    else pm.enableRotate();
    $('ed-herr').querySelectorAll('[data-h]').forEach((b) => b.classList.toggle('activo', b.dataset.h === ed.herr));
  }

  // Escala alrededor del centro en metros (EPSG:3857), para agrandar o achicar sin deformar.
  function escalar(factor) {
    const c = L.CRS.EPSG3857.project(ed.capa.getBounds().getCenter());
    const mover = (ll) => (Array.isArray(ll) ? ll.map(mover) : (() => {
      const p = L.CRS.EPSG3857.project(ll);
      return L.CRS.EPSG3857.unproject(L.point(c.x + (p.x - c.x) * factor, c.y + (p.y - c.y) * factor));
    })());
    ed.capa.pm.disable();
    ed.capa.setLatLngs(mover(ed.capa.getLatLngs()));
    aplicarHerramienta();
    actualizarArea();
  }

  const edAncla = $('ed-panel').parentElement;
  function anclarEditor() {
    const panel = $('ed-panel');
    const destino = st.modo === 'clasificar' ? $('cl-editor') : edAncla;
    if (destino && panel.parentElement !== destino) destino.appendChild(panel);
  }
  function pintarBotonEditar() {
    if ($('cl-editar')) $('cl-editar').hidden = !(ed.dibuja && !ed.capa && st.modo === 'clasificar');
    if ($('ev-editar')) $('ev-editar').hidden = !(ed.dibuja && !ed.capa && st.modo === 'consulta' && st.alerta);
  }

  async function editar() {
    const m = marcas.get(st.alerta);
    if (!ed.dibuja || !m || ed.capa || ed.abriendo) return;
    ed.codigo = st.alerta;
    ed.herr = 'vertices';
    ed.abriendo = true;
    // El polígono vigente se pide sin caché: otra persona pudo corregirlo hace instantes.
    const det = await api(`/alertas/${ed.codigo}`, true).finally(() => { ed.abriendo = false; });
    if (ed.codigo !== st.alerta) return;
    st.detalle = det.properties;
    ed.capa = L.geoJSON(det.geometry, { style: () => ({ color: '#00e5ff', weight: 2.2, fillColor: '#00e5ff', fillOpacity: .12 }) }).getLayers()[0];
    if (!ed.capa) return;
    ed.capa.addTo(mapa);
    ed.capa.on('pm:edit pm:dragend pm:rotateend pm:vertexadded pm:vertexremoved pm:markerdragend', actualizarArea);
    capaAlertas.removeLayer(m.poli);
    capaPuntos.removeLayer(m.punto);
    anclarEditor();
    verEscena('despues', true);
    mapa.flyToBounds(ed.capa.getBounds(), { ...encuadre(90), maxZoom: 18 });
    $('ed-orig').textContent = `(antes: ${ha(st.detalle.superficie_ha)})`;
    $('ed-restaurar').hidden = !st.detalle.editada;
    $('ed-guardar').disabled = false;
    $('ed-panel').hidden = false;
    pintarBotonEditar();
    aplicarHerramienta();
    actualizarArea();
    $('ed-panel').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function cortarDibujo() {
    ed.redibujando = false;
    if (mapa.pm && typeof mapa.pm.globalDrawModeEnabled === 'function' && mapa.pm.globalDrawModeEnabled()) mapa.pm.disableDraw();
  }

  function terminarEdicion() {
    cortarDibujo();
    if (ed.capa) {
      ed.capa.pm.disable();
      ed.capa.pm.disableLayerDrag();
      if (ed.capa.pm.rotateEnabled()) ed.capa.pm.disableRotate();
      mapa.removeLayer(ed.capa);
      ed.capa = null;
    }
    const m = marcas.get(ed.codigo);
    if (m) { capaAlertas.addLayer(m.poli); capaPuntos.addLayer(m.punto); }
    $('ed-panel').hidden = true;
    pintarBotonEditar();
  }

  async function enviarGeometria(metodo, geometria) {
    const r = await fetch(`${API}/alertas/${ed.codigo}/geometria`, {
      method: metodo,
      headers: { 'Content-Type': 'application/json', 'X-XSRF-TOKEN': tokenCsrf() },
      body: geometria ? JSON.stringify(geometria) : undefined,
    });
    if (r.status === 401 || r.status === 403) { irAlLogin(); throw new Error('Ingresa para editar'); }
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || 'No se pudo guardar el polígono');
    return j;
  }

  async function aplicarResultado() {
    const codigo = ed.codigo;
    terminarEdicion();
    if (st.modo === 'clasificar') {
      const det = await api(`/alertas/${codigo}`, true);
      const f = (st.cl.geo?.features || []).find((x) => x.properties.codigo === codigo);
      if (f) {
        f.geometry = det.geometry;
        f.properties.superficie_ha = det.properties.superficie_ha;
        const item = st.cl.cola.find((x) => x.codigo === codigo);
        if (item) item.superficie_ha = det.properties.superficie_ha;
      }
      const g = (st.geo?.features || []).find((x) => x.properties.codigo === codigo);
      if (g) {
        g.geometry = det.geometry;
        g.properties.superficie_ha = det.properties.superficie_ha;
      }
      dibujarAlertas(st.cl.geo.features);
      st.alerta = codigo;
      st.detalle = det.properties;
      const p = st.cl.cola.find((x) => x.codigo === codigo);
      if (p) $('cl-sub').textContent = `${ha(p.superficie_ha)} · detectada el ${fecha(p.fecha_imagen)} · ${p.ambito === 'ZI' ? 'Zona de Influencia' : 'Dentro del ACR'}`;
      if (ed.dibuja) await editar();
      else verEscena('despues', true);
      return;
    }
    if (st.geo) {
      st.geo = await api(`/alertas?acr=${st.acr}&ambito=${st.ambito}&anio=${st.anio}&mes=${st.mes}`, true);
      dibujarAlertas(st.geo.features);
    }
    await verAlerta(codigo, true);
  }

  if ($('cl-editar')) $('cl-editar').onclick = editar;
  if ($('ev-editar')) $('ev-editar').onclick = editar;
  $('ed-herr').querySelectorAll('[data-h]').forEach((b) => (b.onclick = () => { ed.herr = b.dataset.h; aplicarHerramienta(); }));
  $('ed-mas').onclick = () => escalar(1.05);
  $('ed-menos').onclick = () => escalar(1 / 1.05);
  $('ed-cancelar').onclick = terminarEdicion;
  function soltarVector() {
    if (!ed.capa) return;
    try {
      ed.capa.pm.disable();
      ed.capa.pm.disableLayerDrag();
      if (typeof ed.capa.pm.rotateEnabled === 'function' && ed.capa.pm.rotateEnabled()) ed.capa.pm.disableRotate();
    } catch (e) { /* el polígono igual se quita */ }
    mapa.removeLayer(ed.capa);
    ed.capa = null;
  }
  $('ed-eliminar').onclick = () => {
    if (st.modo !== 'clasificar' || !ed.codigo || (!ed.capa && !ed.redibujando)) return;
    if (!confirm('¿Eliminar este vector? Luego dibuja el polígono nuevo. Cancelar lo devuelve sin guardar.')) return;
    soltarVector();
    const rojo = marcas.get(ed.codigo);
    if (rojo) {
      capaAlertas.removeLayer(rojo.poli);
      capaPuntos.removeLayer(rojo.punto);
    }
    ed.redibujando = true;
    $('ed-guardar').disabled = true;
    $('ed-ha').textContent = '–';
    $('ed-orig').textContent = 'Doble clic cierra el polígono nuevo.';
    mapa.pm.enableDraw('Polygon', {
      snappable: false,
      allowSelfIntersection: false,
      finishOn: 'dblclick',
      templineStyle: { color: '#00e5ff', weight: 2 },
      hintlineStyle: { color: '#00e5ff', dashArray: '4 4' },
      pathOptions: { color: '#00e5ff', weight: 2.2, fillColor: '#00e5ff', fillOpacity: 0.12 },
    });
  };
  mapa.on('pm:create', (e) => {
    if (!ed.redibujando) {
      mapa.removeLayer(e.layer);
      return;
    }
    cortarDibujo();
    ed.capa = e.layer;
    ed.herr = 'vertices';
    ed.capa.on('pm:edit pm:dragend pm:rotateend pm:vertexadded pm:vertexremoved pm:markerdragend', actualizarArea);
    $('ed-guardar').disabled = false;
    aplicarHerramienta();
    actualizarArea();
  });
  $('ed-guardar').onclick = async () => {
    try {
      const j = await enviarGeometria('PUT', ed.capa.toGeoJSON().geometry);
      toast(`Polígono guardado · ${ha(j.superficieHa)}`);
      await aplicarResultado();
    } catch (e) { toast(e.message); }
  };
  $('ed-restaurar').onclick = async () => {
    if (!confirm('¿Restaurar el polígono original de la GDB? Se perderá la corrección.')) return;
    try {
      await enviarGeometria('DELETE');
      toast('Polígono original restaurado');
      await aplicarResultado();
    } catch (e) { toast(e.message); }
  };

  /* ---------- Paso 5: reporte ---------- */
  const urlReporte = () => `${API}/alertas/${st.detalle.codigo}/reporte.pdf`;
  function renderReporte() {
    const d = st.detalle, e = st.escenas;
    const antes = e.find((x) => x.momento === 'antes'), despues = e.find((x) => x.momento === 'despues');
    $('rep-prev').innerHTML = `<div class="rp-pdf"><i class="fas fa-file-pdf"></i><div><b>Reporte técnico ${esc(d.codigo_reporte || d.codigo)}</b>
        <small>${esc(d.acr_nombre)} · ${esc(d.region)} · 1 página A4</small></div></div>
      <ul class="rp-lista">
        <li><i class="fas fa-location-dot"></i> Ubicación (circunscripción, ACR, sector, OLV y lugar poblado cercanos) y mapa</li>
        <li><i class="fas fa-satellite"></i> ${antes && despues ? `Sentinel-2 antes (${fecha(antes.fecha)}) y después (${fecha(despues.fecha)}) con el polígono` : 'Sin par de imágenes Sentinel-2 todavía'}</li>
        <li><i class="fas fa-clipboard-list"></i> Datos de monitoreo, afectación, producción y elaboración</li>
      </ul>
      <a class="btn-sec rp-abrir" href="${urlReporte()}" target="_blank" rel="noopener"><i class="fas fa-up-right-from-square"></i> Abrir PDF</a>`;
  }
  $('ir-5').onclick = () => { if (ed.capa) terminarEdicion(); renderReporte(); desbloquear(5); };
  $('ir-const').onclick = () => {
    if (!st.alerta) return;
    window.open(`/constatacion.html?codigo=${encodeURIComponent(st.alerta)}`, '_blank');
  };
  $('rep-descargar').onclick = () => {
    const a = Object.assign(document.createElement('a'), { href: urlReporte(), download: '' });
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  /* ====================================================== MODO CLASIFICAR */
  async function cambiarModo(modo) {
    if (modo !== 'clasificar' && (ed.capa || ed.redibujando)) terminarEdicion();
    st.modo = modo;
    document.querySelectorAll('.rail-btn[data-modo]').forEach((b) => b.classList.toggle('activo', b.dataset.modo === modo));
    $('modo-consulta').hidden = modo !== 'consulta';
    $('modo-clasificar').hidden = modo !== 'clasificar';
    $('cab-sub').textContent = modo === 'consulta' ? 'Consulta de alertas' : 'Bandeja de clasificación';
    if (modo === 'clasificar') iniciarClasificacion();
    else await traerLoGuardado();
  }

  async function traerLoGuardado() {
    const acr = ($('cl-acr') && $('cl-acr').value) || st.acr;
    const ambito = ($('cl-ambito') && $('cl-ambito').value) || st.ambito || 'ambos';
    let anio = st.anio;
    let mes = st.mes;
    const mv = $('cl-mes') && $('cl-mes').value;
    if (mv && mv.includes('-')) {
      const partes = mv.split('-');
      anio = Number(partes[0]);
      mes = Number(partes[1]);
    }
    if (!acr || !anio || !mes) {
      if (st.geo) dibujarAlertas(st.geo.features);
      return;
    }
    st.acr = acr;
    st.ambito = ambito;
    st.anio = anio;
    st.mes = mes;
    const facr = $('f-acr');
    if (facr && [...facr.options].some((o) => o.value === acr)) facr.value = acr;
    const famb = $('f-ambito');
    if (famb && [...famb.options].some((o) => o.value === ambito)) famb.value = ambito;
    try {
      await cargarResumen();
    } catch (e) {
      if (st.geo) dibujarAlertas(st.geo.features);
    }
  }
  document.querySelectorAll('.rail-btn[data-modo]').forEach((b) => (b.onclick = () => cambiarModo(b.dataset.modo)));

  function notaCodigo(codigo) {
    const pref = String(codigo || '').split('-')[0];
    const region = { LOR: 'Loreto', SMA: 'San Martín', CUS: 'Cusco' }[pref] || 'la región';
    return `${codigo} es el código de trabajo: ${region}, año de la imagen e identificador de origen. Se usa igual si la alerta está pendiente o ya clasificada. El código oficial del PDF es el de la GDB (por ejemplo ACR10-2026-084).`;
  }

  async function iniciarClasificacion() {
    const esp = $('cl-especialista');
    if (esp && !esp.value) esp.value = localStorage.getItem('atd-especialista') || '';
    if (esp) esp.onchange = () => localStorage.setItem('atd-especialista', esp.value.trim());
    if (!st.territorios.length) st.territorios = await api('/territorios');
    if (!st.catalogos) st.catalogos = await api('/catalogos');
    if (!$('cl-causas').children.length) {
      $('cl-causas').innerHTML = st.catalogos.causas.filter((c) => c.resultado === 'antropica')
        .map((c) => `<button data-v="${c.id}">${esc(c.nombre)}</button>`).join('');
      $('cl-causas').querySelectorAll('button').forEach((b) => (b.onclick = () => { st.cl.causa = +b.dataset.v; st.cl.desdeRed = false; pintarForm(); pintarPropuesta('cl-red', st.alerta); }));
      $('cl-conf').innerHTML = st.catalogos.confiabilidad.map((c) => `<button data-v="${c.id}">${esc(c.nombre)}</button>`).join('');
      $('cl-bosque').innerHTML = st.catalogos.tipoBosque.map((c) => `<button data-v="${c.id}">${esc(c.nombre)}</button>`).join('');
      $('cl-conf').querySelectorAll('button').forEach((b) => (b.onclick = () => { st.cl.conf = +b.dataset.v; st.cl.desdeRed = false; pintarForm(); pintarPropuesta('cl-red', st.alerta); }));
      $('cl-bosque').querySelectorAll('button').forEach((b) => (b.onclick = () => { st.cl.bosque = +b.dataset.v; pintarForm(); }));
    }
    if (!st.cl.acrs) {
      const conPend = [];
      for (const t of st.territorios.filter((x) => x.tipo === 'ACR')) {
        const per = await api(`/periodos?acr=${t.codigo}&ambito=ambos`);
        if (per.length) conPend.push([t, per]);
      }
      st.cl.periodos = new Map(conPend.map(([t, per]) => [t.codigo, per]));
      st.cl.acrs = conPend.map(([t]) => t);
      const regiones = [...new Map(st.cl.acrs.map((t) => [t.region, t.regionNombre])).entries()];
      $('cl-region').innerHTML = regiones.map(([cod, nom]) => `<option value="${esc(cod)}">${esc(nom)}</option>`).join('');
      $('cl-region').onchange = () => { llenarAcrsCl(); llenarMesesCl(); cargarCola(); };
      $('cl-ambito').onchange = async () => {
        const acr = $('cl-acr').value;
        if (acr) {
          const per = await api(`/periodos?acr=${acr}&ambito=${$('cl-ambito').value}`);
          st.cl.periodos.set(acr, per);
          llenarMesesCl();
        }
        cargarCola();
      };
      $('cl-acr').onchange = () => { llenarMesesCl(); cargarCola(); };
      $('cl-mes').onchange = cargarCola;
      llenarAcrsCl();
      llenarMesesCl();
    }
    await cargarCola();
  }

  function llenarAcrsCl() {
    const region = $('cl-region').value;
    const acrs = (st.cl.acrs || []).filter((t) => t.region === region);
    $('cl-acr').innerHTML = acrs.map((t) => `<option value="${t.codigo}">${esc(t.nombre)}</option>`).join('');
  }

  function llenarMesesCl() {
    const per = st.cl.periodos.get($('cl-acr').value) || [];
    $('cl-mes').innerHTML = per.map((p) => `<option value="${p.anio}-${p.mes}">${MESES[p.mes - 1]} ${p.anio} (${p.alertas})</option>`).join('');
  }

  async function cargarCola() {
    const acr = $('cl-acr').value;
    const ambito = $('cl-ambito').value || 'ambos';
    const [anio, mes] = ($('cl-mes').value || '-').split('-');
    if (!acr || !anio) return;
    const geo = await api(`/alertas?acr=${acr}&ambito=${ambito}&anio=${anio}&mes=${mes}`);
    st.cl.geo = geo;
    st.cl.cola = geo.features.map((f) => f.properties)
      .sort((x, y) => (y.con_imagen - x.con_imagen) || (y.estado === 'pendiente') - (x.estado === 'pendiente') || y.superficie_ha - x.superficie_ha);
    dibujarAlertas(geo.features);
    st.acr = acr;
    await cargarLimitesOficiales();
    capaLimites.setStyle(capaLimites.options.style);
    if (mapa.hasLayer(capaAlertas)) capaAlertas.bringToFront();
    if (mapa.hasLayer(capaPuntos)) capaPuntos.bringToFront();
    enfocarAcr();
    $('cl-form').hidden = true;
    await propuestasRedCargar();
    await iaEstado();
    renderCola();
    if ($('c-gfp')?.checked) verCapaGfp(true, false);
  }

  async function cargarCandidatasIa() {
    const acr = $('cl-acr')?.value;
    if (!acr) return;
    if ($('c-gfp') && !$('c-gfp').checked) {
      $('c-gfp').checked = true;
      if ($('f-c-gfp')) $('f-c-gfp').checked = true;
    }
    const geo = await api(`/ia/candidatas?acr=${acr}&estado=candidata`);
    ia.candidatas = geo;
    await verCapaGfp(true, false);
    const lista = $('cl-ia-lista');
    if (!lista) return;
    if (!geo.features?.length) {
      lista.innerHTML = '<p class="ayuda">No hay candidatas pendientes en este ACR.</p>';
      return;
    }
    lista.innerHTML = geo.features.map((f) => {
      const p = f.properties;
      return `<div class="item" data-id="${p.id}">
        <span><strong>${esc(p.codigo)}</strong><small>${esc(p.tipo)} · ${num(p.superficie_ha)} ha · ${p.alerta_codigo ? 'cubre ' + esc(p.alerta_codigo) : 'sin alerta GeoBosques'}</small></span>
        <span class="ops">
          <button type="button" class="btn-sec" data-acc="ok" title="Confirmar">✓</button>
          <button type="button" class="btn-sec" data-acc="no" title="Descartar">✕</button>
        </span></div>`;
    }).join('');
    lista.querySelectorAll('.item').forEach((el) => {
      const id = el.dataset.id;
      const feat = geo.features.find((f) => String(f.properties.id) === id);
      el.querySelector('strong').onclick = () => {
        if (feat) mapa.flyToBounds(L.geoJSON(feat).getBounds(), { padding: [40, 40], maxZoom: 15 });
      };
      el.querySelector('[data-acc="ok"]').onclick = () => revisarCandidata(id, 'confirmada');
      el.querySelector('[data-acc="no"]').onclick = () => revisarCandidata(id, 'descartada');
    });
  }

  async function revisarCandidata(id, estado) {
    const r = await fetch(`${API}/ia/candidatas/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', 'X-XSRF-TOKEN': tokenCsrf() },
      body: JSON.stringify({ estado }),
    });
    if (!r.ok) { toast('No se pudo actualizar la candidata'); return; }
    toast(estado === 'confirmada' ? 'Quedó en Alertas GFP Subnacional, fuera del conteo de GeoBosques' : 'Descartada de Alertas GFP Subnacional');
    cargarCandidatasIa();
  }

  if ($('cl-ia-cargar')) $('cl-ia-cargar').onclick = () => cargarCandidatasIa().catch((e) => toast(e.message));
  if ($('cl-ia-buscar')) $('cl-ia-buscar').onclick = async () => {
    const acr = $('cl-acr')?.value;
    if (!acr) return;
    toast('Buscando candidatas propias… puede tardar varios minutos');
    const r = await fetch(`${API}/ia/candidatas/importar`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-XSRF-TOKEN': tokenCsrf() },
      body: JSON.stringify({ acr, dias: 30 }),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { toast(d.error || 'No se pudo lanzar la búsqueda'); return; }
    toast(`Trabajo ${d.trabajo} en cola · se irán cargando al terminar`);
  };

  function renderCola() {
    const cola = st.cl.cola;
    const pend = cola.filter((p) => p.estado === 'pendiente' && !st.cl.duda[p.codigo]).length;
    const hechas = cola.filter((p) => p.estado === 'validada').length;
    const duda = cola.filter((p) => p.estado === 'pendiente' && st.cl.duda[p.codigo]).length;
    $('cl-cola-cab').innerHTML = `<span><b>${pend}</b> por clasificar · ${hechas} guardadas · ${duda} en duda</span><span>${cola.filter((p) => p.con_imagen).length} con Sentinel-2</span>`;
    $('cl-cola').innerHTML = `<div class="progreso"><i style="width:${cola.length ? ((cola.length - pend) / cola.length) * 100 : 0}%"></i></div>` + cola.map((p) => {
      const hecha = st.cl.hechas[p.codigo];
      const lectura = lecturaRed(p.codigo);
      const c = hecha ? hecha.resultado : (p.estado === 'pendiente' && lectura ? lectura.resultado : clase(p));
      const rotulo = hecha
        ? `✓ ${TEXTO[c]}`
        : (p.estado !== 'pendiente' ? TEXTO[clase(p)] : (lectura ? `Red · ${lectura.causaNombre}` : 'Sin lectura de la red'));
      const redGuardada = lectura && (hecha || p.estado !== 'pendiente') ? ` · Red · ${lectura.causaNombre}` : '';
      const mini = p.con_imagen ? `style="background-image:url('${API}/alertas/${p.codigo}/imagen/despues.png')"` : '';
      return `<button class="item" data-c="${esc(p.codigo)}"><span class="miniatura" ${mini}>${p.con_imagen ? '' : '<i class="fas fa-satellite"></i>'}</span>
        <span><strong>${esc(p.codigo)}</strong><small>${fecha(p.fecha_imagen)} · ${p.ambito === 'ZI' ? 'ZI' : 'ACR'} · ${p.con_imagen ? 'imagen lista' : 'sin imagen aún'}${redGuardada}</small>
        <span class="chip" style="--c:${COLOR[c]};margin-top:5px">${esc(rotulo)}</span></span>
        <span class="ha">${num(p.superficie_ha)}<small>ha</small></span></button>`;
    }).join('');
    $('cl-cola').querySelectorAll('.item').forEach((b) => (b.onclick = () => abrirClasificacion(b.dataset.c)));
    const filas = cola.map((p) => {
      const hecha = st.cl.hechas[p.codigo];
      const lectura = !hecha && p.estado === 'pendiente' ? lecturaRed(p.codigo) : null;
      const causa = hecha?.causaNombre || p.causa || lectura?.causaNombre || (p.estado === 'pendiente' ? 'Pendiente' : '');
      return `<tr><td>${esc(p.codigo)}</td><td>${p.ambito === 'ZI' ? 'ZI' : 'ACR'}</td><td>${num(p.lon, 5)}</td><td>${num(p.lat, 5)}</td><td>${esc(causa)}</td><td>${hecha ? 'Clasificada en sesión' : (p.estado === 'pendiente' ? 'Pendiente' : 'Validada')}</td></tr>`;
    }).join('');
    $('cl-cola').insertAdjacentHTML('beforeend', `<div class="cl-tabla-wrap"><table class="cl-tabla"><thead><tr><th>Código</th><th>Ámbito</th><th>X</th><th>Y</th><th>Causa</th><th>Estado</th></tr></thead><tbody>${filas}</tbody></table></div>
      <button type="button" class="btn-sec" id="cl-csv" style="margin-top:8px"><i class="fas fa-download"></i> Descargar coordenadas</button>`);
    $('cl-csv').onclick = () => {
      const header = ['codigo', 'ambito', 'x', 'y', 'causa', 'estado'];
      const lineas = [header.join(',')].concat(cola.map((p) => {
        const hecha = st.cl.hechas[p.codigo];
        const lectura = !hecha && p.estado === 'pendiente' ? lecturaRed(p.codigo) : null;
        const causa = hecha?.causaNombre || p.causa || lectura?.causaNombre || '';
        const estado = p.estado === 'pendiente' && st.cl.duda[p.codigo] ? 'en_duda' : p.estado;
        return [p.codigo, p.ambito === 'ZI' ? 'ZI' : 'ACR', p.lon, p.lat, `"${String(causa).replaceAll('"', '""')}"`, estado].join(',');
      }));
      const blob = new Blob(['\ufeff' + lineas.join('\n')], { type: 'text/csv;charset=utf-8' });
      const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: 'alertas-clasificar.csv' });
      a.click();
      URL.revokeObjectURL(a.href);
    };
  }

  async function abrirClasificacion(codigo) {
    st.cl.idx = st.cl.cola.findIndex((p) => p.codigo === codigo);
    const p = st.cl.cola[st.cl.idx];
    if (!p) return;
    const previa = st.cl.hechas[codigo];
    const ya = p.estado === 'validada';
    await propuestasRedCargar();
    await iaEstado();
    const lectura = !previa && !ya ? lecturaRed(codigo) : null;
    Object.assign(st.cl, {
      resultado: previa?.resultado || (ya ? p.resultado : null) || lectura?.resultado || null,
      causa: previa?.causa || (ya ? p.causa_id : null) || lectura?.causa || null,
      conf: previa?.conf || (!ya && lectura ? lectura.conf : 1),
      bosque: previa?.bosque || 1,
      desdeRed: Boolean(lectura),
    });
    $('cl-conclusion').value = previa?.conclusion || '';
    $('cl-codigo').textContent = p.codigo;
    $('cl-codigo-nota').textContent = notaCodigo(p.codigo);
    pintarPropuesta('cl-red', codigo);
    pintarIa('cl-ia', codigo);
    $('cl-sub').textContent = `${ha(p.superficie_ha)} · detectada el ${fecha(p.fecha_imagen)} · ${p.ambito === 'ZI' ? 'Zona de Influencia' : 'Dentro del ACR'}`;
    $('cl-cola').hidden = true; $('cl-cola-cab').hidden = true; $('cl-form').hidden = false;
    if ($('cl-guia')) $('cl-guia').open = false;
    requestAnimationFrame(() => $('cl-form').scrollIntoView({ block: 'start' }));
    $('cl-comparador').innerHTML = '<div class="sin-imagen"><i class="fas fa-spinner fa-spin"></i>Cargando imágenes…</div>';
    pintarForm();
    if (ed.capa) terminarEdicion();
    const feat = st.cl.geo.features.find((f) => f.properties.codigo === codigo);
    const escenas = await api(`/alertas/${codigo}/evidencia`);
    st.escenas = escenas;
    st.alerta = codigo;
    comparador($('cl-comparador'), escenas, feat?.geometry, codigo, p.fecha_imagen);
    const hayImagen = escenas.some((e) => e.momento === 'despues' && e.recorte);
    if ($('cl-mapa-nota')) {
      $('cl-mapa-nota').textContent = hayImagen
        ? 'La imagen Sentinel de después está en el mapa, debajo del polígono. Arrastra los vértices para corregirlo.'
        : 'Esta alerta todavía no tiene imagen Sentinel en el mapa. El polígono se edita sobre el fondo.';
    }
    if (ed.dibuja) await editar();
    else {
      verEscena(hayImagen ? 'despues' : '', true);
      resaltar(codigo);
    }
  }

  function pintarForm() {
    $('cl-resultado').querySelectorAll('.op').forEach((b) => b.classList.toggle('sel', b.dataset.v === st.cl.resultado));
    $('cl-bloque-causa').hidden = st.cl.resultado !== 'antropica';
    $('cl-causas').querySelectorAll('button').forEach((b) => b.classList.toggle('sel', +b.dataset.v === st.cl.causa));
    $('cl-conf').querySelectorAll('button').forEach((b) => b.classList.toggle('activo', +b.dataset.v === st.cl.conf));
    $('cl-bosque').querySelectorAll('button').forEach((b) => b.classList.toggle('activo', +b.dataset.v === st.cl.bosque));
    $('cl-guardar').disabled = !ed.habilitada || !st.cl.resultado || (st.cl.resultado === 'antropica' && !st.cl.causa);
  }

  $('cl-resultado').querySelectorAll('.op').forEach((b) => (b.onclick = () => elegirResultado(b.dataset.v)));
  function elegirResultado(v) {
    st.cl.resultado = v;
    st.cl.desdeRed = false;
    if (v !== 'antropica') st.cl.causa = null;
    pintarForm();
    pintarPropuesta('cl-red', st.alerta);
  }

  function cerrarForm() {
    if (ed.capa) terminarEdicion();
    verEscena('');
    $('cl-form').hidden = true; $('cl-cola').hidden = false; $('cl-cola-cab').hidden = false;
    renderCola();
  }
  $('cl-cerrar').onclick = cerrarForm;

  function siguiente() {
    const cola = st.cl.cola;
    for (let k = 1; k <= cola.length; k++) {
      const p = cola[(st.cl.idx + k) % cola.length];
      if (p.estado === 'pendiente' && !st.cl.duda[p.codigo]) return abrirClasificacion(p.codigo);
    }
    const duda = cola.filter((p) => p.estado === 'pendiente' && st.cl.duda[p.codigo]).length;
    toast(duda ? `No quedan pendientes nuevas. ${duda} siguen en duda.` : 'Bandeja completa. No quedan alertas pendientes en este periodo.');
    cerrarForm();
  }

  function saltar() {
    const p = st.cl.cola[st.cl.idx];
    if (p && p.estado === 'pendiente') st.cl.duda[p.codigo] = true;
    siguiente();
  }

  async function guardar() {
    if ($('cl-guardar').disabled || st.cl.guardando) return;
    const p = st.cl.cola[st.cl.idx];
    const especialista = ($('cl-especialista').value || '').trim() || 'Sin nombre';
    localStorage.setItem('atd-especialista', $('cl-especialista').value.trim());
    const causaNombre = st.catalogos?.causas?.find((c) => c.id === st.cl.causa)?.nombre
      || (st.cl.resultado === 'natural' ? 'Natural' : st.cl.resultado === 'falsa' ? 'Falsa alerta' : '');
    const conclusion = $('cl-conclusion').value.trim();
    st.cl.guardando = true;
    $('cl-guardar').disabled = true;
    try {
      const r = await fetch(`${API}/alertas/${p.codigo}/clasificacion`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'X-XSRF-TOKEN': tokenCsrf() },
        body: JSON.stringify({
          resultado: st.cl.resultado,
          causaId: st.cl.causa,
          confiabilidadId: st.cl.conf,
          tipoBosqueId: st.cl.bosque,
          conclusion,
          especialista,
        }),
      });
      if (r.status === 401 || r.status === 403) {
        $('cl-guardar').disabled = false;
        irAlLogin();
        return;
      }
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || 'No se pudo guardar');
      p.estado = 'validada';
      p.resultado = j.resultado || st.cl.resultado;
      p.causa = j.causa || causaNombre;
      p.causa_id = j.causaId || st.cl.causa;
      const fg = (st.geo?.features || []).find((x) => x.properties.codigo === p.codigo);
      if (fg && fg.properties !== p) {
        fg.properties.estado = 'validada';
        fg.properties.resultado = p.resultado;
        fg.properties.causa = p.causa;
        fg.properties.causa_id = p.causa_id;
      }
      delete st.cl.duda[p.codigo];
      st.cl.hechas[p.codigo] = {
        resultado: st.cl.resultado, causa: p.causa_id, causaNombre: p.causa, conf: st.cl.conf,
        bosque: st.cl.bosque, conclusion, especialista,
      };
      const caja = $('cl-ultimo');
      caja.hidden = false;
      caja.innerHTML = `<b>Guardada en la base</b><br>
        ${esc(p.codigo)} · ${esc(TEXTO[st.cl.resultado])}${p.causa && st.cl.resultado === 'antropica' ? ' · ' + esc(p.causa) : ''}<br>
        Especialista: ${esc(especialista)}<br>
        ${conclusion ? 'Conclusión: ' + esc(conclusion) + '<br>' : ''}
        Si cierra el navegador, esta decisión sigue en la alerta. La conclusión sale en el PDF.`;
      const m = marcas.get(p.codigo);
      if (m) {
        m.p = { ...m.p, estado: 'validada', resultado: st.cl.resultado, causa: p.causa };
        m.poli.setStyle(estiloAlerta(m.p, false));
        m.punto.setStyle({ fillColor: COLOR[st.cl.resultado] });
      }
      toast(`${p.codigo} quedó guardada como "${TEXTO[st.cl.resultado]}"`);
      siguiente();
    } catch (e) {
      toast(e.message);
      pintarForm();
    } finally {
      st.cl.guardando = false;
    }
  }

  $('cl-guardar').onclick = guardar;
  $('cl-saltar').onclick = saltar;

  document.addEventListener('keydown', (e) => {
    if (st.modo !== 'clasificar' || $('cl-form').hidden || e.target.tagName === 'TEXTAREA' || e.target.tagName === 'INPUT') return;
    const k = e.key.toLowerCase();
    if (k === 'a') elegirResultado('antropica');
    else if (k === 'n') elegirResultado('natural');
    else if (k === 'f') elegirResultado('falsa');
    else if (k === 'u' || k === 's') saltar();
    else if (k === 'enter') guardar();
    else if (k === 'escape') cerrarForm();
  });

  /* ====================================================== GENERAL */
  $('btn-panel').onclick = () => {
    const oculto = $('panel').classList.toggle('oculto');
    document.body.classList.toggle('sin-panel', oculto);
    $('btn-panel').querySelector('i').className = oculto ? 'fas fa-angles-right' : 'fas fa-angles-left';
    setTimeout(() => mapa.invalidateSize(), 320);
  };
  $('btn-acerca').onclick = () => $('dlg-acerca').showModal();
  $('acerca-guia').onclick = () => { $('dlg-acerca').close(); $('dlg-tutorial').showModal(); };
  const recordarTutorial = () => {
    try { localStorage.setItem('atd-tutorial', $('tut-siempre').checked ? 'si' : 'no'); } catch (e) {}
  };
  $('dlg-tutorial').addEventListener('close', recordarTutorial);
  try {
    if (localStorage.getItem('atd-tutorial') !== 'no') $('dlg-tutorial').showModal();
  } catch (e) {}
  $('btn-tema').onclick = () => {
    const oscuro = document.documentElement.dataset.tema === 'oscuro';
    if (oscuro) delete document.documentElement.dataset.tema;
    else document.documentElement.dataset.tema = 'oscuro';
    try { localStorage.setItem('atd-tema', oscuro ? 'claro' : 'oscuro'); } catch (e) {}
  };
  const guia = $('cl-guia');
  if (guia) {
    try { if (localStorage.getItem('atd-guia') === 'cerrada') guia.open = false; } catch (e) {}
    guia.addEventListener('toggle', () => {
      try { localStorage.setItem('atd-guia', guia.open ? 'abierta' : 'cerrada'); } catch (e) {}
    });
  }

  // Enlace directo desde el reporte PDF: /?alerta=LOR-2026-0205
  async function abrirEnlace(codigo) {
    if (!/^[A-Z]{3}-\d{4}-\d{4,6}$/.test(codigo)) return;
    const d = (await api(`/alertas/${codigo}`)).properties;
    const t = st.territorios.find((x) => x.codigo === d.acr);
    if (!t) return;
    await elegirRegion(t.region);
    await elegirAcr(d.acr);
    const idx = st.eje.findIndex((p) => p.anio === d.anio && p.mes === d.mes);
    if (idx >= 0) {
    $('f-desde').value = String(idx);
    $('f-hasta').value = String(idx);
    st.calAnio = d.anio;
    calAncla = null;
    pintarEtiquetasPeriodo();
    }
    st.anio = d.anio; st.mes = d.mes;
    await cargarResumen();
    desbloquear(3);
    await verAlerta(codigo);
  }

  (async function iniciar() {
    sincronizacion();
    cargarLimitesOficiales().catch(() => {});
    cargarPropuesta();
    try {
      st.territorios = await api('/territorios');
      llenarRegiones();
      try {
        st.catalogos = await api('/catalogos');
        $('f-causa').innerHTML = '<option value="">Todas</option>' + st.catalogos.causas
          .map((c) => `<option value="${c.id}">${esc(c.nombre)}</option>`).join('');
      } catch { /* el filtro de causa queda en Todas */ }
      const enlace = new URLSearchParams(location.search).get('alerta');
      if (enlace) {
        await abrirEnlace(enlace).catch(() => toast('No se encontró la alerta del enlace'));
      } else if ($('f-region').options.length) {
        const loreto = [...$('f-region').options].find((op) => /loreto/i.test(op.value) || /loreto/i.test(op.textContent));
        $('f-region').value = (loreto || $('f-region').options[0]).value;
        await alCambiarRegion();
      }
    } catch (e) {
      $('f-error').hidden = false;
      $('f-error').textContent = 'No se pudo conectar con el servicio ATD.';
    }
  })();
})();
