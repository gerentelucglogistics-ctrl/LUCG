// Guías en PDF por rol (fase 4.4, D-11): arma cada PDF desde docs/guias/<carpeta>/guia.html y sus capturas, y comprueba
// el resultado. Se usa por scripts/guias-pdf.sh.
//
// En la fuente, cada bloque de pasos es un `.paso` con sus `.numero` y, si lleva captura,
// `<figure data-captura="nombre" data-marcas="1,2"><img src="capturas/nombre.png" alt="…"></figure>`. El spec
// e2e/guias-capturas.spec.ts deja junto a cada PNG un JSON con el tamaño del recorte en px de CSS, el texto más pequeño,
// el texto visible y la caja de cada control; `data-marcas` dice qué número va sobre cada control, en ese orden.
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const RAIZ = path.resolve(__dirname, "..");
const GUIAS = path.resolve(process.env.GUIAS_DIR ?? path.join(RAIZ, "docs/guias"));
const UI = path.join(RAIZ, "packages/ui/src");
const LOGO = path.join(RAIZ, "brand/LUCG_Logistics_logo.svg");
/** Código de la consola, de la app y de sus componentes: ahí debe existir cada botón que la guía escribe entre «». */
const CODIGO = ["apps/web/src", "apps/driver/src", "packages/ui/src"];

const CARTA = { ancho: 216, alto: 279, margen: 48, pie: 56, letraPie: 14, escala: 0.75 };
const A6 = { ancho: 105, alto: 148, margen: 16, pie: 32, letraPie: 10, escala: 1 };
const ROLES = {
  coordinacion: { archivo: "guia-coordinacion.pdf", titulo: "Guía de coordinación", para: "coordinación", maximo: 6, ...CARTA },
  bodega: { archivo: "guia-bodega.pdf", titulo: "Guía de bodega", para: "bodega", maximo: 4, ...CARTA },
  repartidor: { archivo: "guia-repartidores.pdf", titulo: "Guía del repartidor", para: "repartidores", maximo: 12, ...A6 },
};

const MAX_BYTES = 5 * 1024 * 1024;
const MIN_TEXTO_PX = 10;
const PX_POR_MM = 96 / 25.4;
const PT_POR_MM = 72 / 25.4;
const CORREO = /[\p{L}\p{N}._%+-]+@[\p{L}\p{N}.-]+\.\p{L}{2,}/u;
/** Celular colombiano: diez dígitos que empiezan por 3, con o sin +57 y separadores. */
const CELULAR = /(?<![\p{L}\p{N}])(\+?57[\s.-]?)?3\d{2}[\s.-]?\d{3}[\s.-]?\d{4}(?![\p{L}\p{N}])/u;
/** Un identificador interno en una captura (p. ej. el usuario de la cabecera). */
const UUID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i;

function uso() {
  console.error("uso: bash scripts/guias-pdf.sh [--comprobar] [coordinacion|bodega|repartidor]");
  process.exit(2);
}

const fuente = (rol) => path.join(GUIAS, rol, "guia.html");

/** tokens.css y fuentes.css tal cual, para un navegador sin Tailwind y sin servidor. */
function estilos(g) {
  const tokens = fs.readFileSync(path.join(UI, "tokens.css"), "utf8").replace("@theme {", ":root {");
  const fuentes = fs.readFileSync(path.join(UI, "fuentes.css"), "utf8").replace(/url\("([^"]+)"\)/g, (_, ruta) => {
    const datos = fs.readFileSync(path.resolve(UI, ruta)).toString("base64");
    return `url("data:font/woff2;base64,${datos}")`;
  });
  const pagina = `@page {
    size: ${g.ancho}mm ${g.alto}mm;
    margin: ${g.margen}px ${g.margen}px ${g.pie}px;
    @bottom-center {
      content: "LUCG LOGISTICS · ${g.titulo} · página " counter(page) " de " counter(pages);
      font-family: var(--font-sans);
      font-size: ${g.letraPie}px;
      color: var(--color-muted);
    }
  }`;
  return [tokens, fuentes, fs.readFileSync(path.join(RAIZ, "docs/guias/guia.css"), "utf8"), pagina].join("\n");
}

function capturas(rol) {
  const carpeta = path.join(GUIAS, rol, "capturas");
  if (!fs.existsSync(carpeta)) return {};
  return Object.fromEntries(
    fs
      .readdirSync(carpeta)
      .filter((f) => f.endsWith(".json"))
      .map((f) => [f.slice(0, -5), JSON.parse(fs.readFileSync(path.join(carpeta, f), "utf8"))]),
  );
}

/** Abre la fuente con la plantilla, coloca los números sobre las capturas y devuelve lo que hay que comprobar. */
async function armar(navegador, rol) {
  const g = ROLES[rol];
  const ancho = Math.floor(g.ancho * PX_POR_MM - 2 * g.margen);
  const page = await navegador.newPage({ viewport: { width: ancho, height: 900 } });
  await page.emulateMedia({ media: "print" });
  await page.goto(pathToFileURL(fuente(rol)).href, { waitUntil: "load" });
  await page.addStyleTag({ content: estilos(g) });
  const informe = await page.evaluate(
    async ({ json, logo, version, para, minimo, escala }) => {
      const problemas = [];
      for (const e of document.querySelectorAll("img[data-logo]")) e.src = logo;
      for (const e of document.querySelectorAll("[data-version]")) e.textContent = `Para ${para} · Versión ${version}`;

      const textos = [];
      for (const figura of document.querySelectorAll("figure")) {
        const img = figura.querySelector("img");
        const nombre = figura.dataset.captura;
        if (!img?.getAttribute("alt")?.trim()) problemas.push(`captura sin texto alternativo: ${nombre}`);
        const datos = json[nombre];
        if (!img || !datos) {
          problemas.push(`falta la captura o su JSON: ${nombre}`);
          continue;
        }
        const marcas = (figura.dataset.marcas ?? "").split(",").filter(Boolean);
        if (marcas.length !== datos.controles.length) {
          problemas.push(`${nombre}: ${marcas.length} números para ${datos.controles.length} controles`);
        }
        const numeros = [...(figura.closest(".paso")?.querySelectorAll(".numero") ?? [])].map((n) => n.textContent.trim());
        for (const m of marcas) if (!numeros.includes(m)) problemas.push(`${nombre}: el número ${m} no está en su paso`);

        const lienzo = document.createElement("div");
        lienzo.className = "lienzo";
        lienzo.style.width = `${datos.ancho * escala}px`;
        img.replaceWith(lienzo);
        lienzo.append(img);
        datos.controles.slice(0, marcas.length).forEach((c, i) => {
          const [x, y, traslado] = {
            izquierda: [c.x, c.y + c.alto / 2, "-100%, -50%"],
            derecha: [c.x + c.ancho, c.y + c.alto / 2, "0, -50%"],
            arriba: [c.x + c.ancho / 2, c.y, "-50%, -100%"],
            abajo: [c.x + c.ancho / 2, c.y + c.alto, "-50%, 0"],
          }[c.lado];
          const marca = document.createElement("span");
          marca.className = "marca";
          marca.textContent = marcas[i];
          marca.style.left = `${(x / datos.ancho) * 100}%`;
          marca.style.top = `${(y / datos.alto) * 100}%`;
          marca.style.transform = `translate(${traslado})`;
          lienzo.append(marca);
        });
        await img.decode().catch(() => problemas.push(`no se pudo leer la imagen de ${nombre}`));
        const impreso = (datos.textoMinimo * lienzo.getBoundingClientRect().width) / datos.ancho;
        if (impreso < minimo) problemas.push(`${nombre}: texto de ${impreso.toFixed(1)}px, menos de ${minimo}px`);
        textos.push(datos.texto, img.alt);
      }

      const texto = document.body.innerText;
      const bloques = [...document.querySelectorAll(".paso")];
      bloques.forEach((bloque, i) => {
        for (const extremo of ["ini", "fin"]) {
          const t = document.createElement("a");
          t.id = `bloque-${i}-${extremo}`;
          t.href = `#${t.id}`;
          t.className = "testigo";
          t.setAttribute("aria-hidden", "true");
          t.textContent = ".";
          t.style[extremo === "ini" ? "top" : "bottom"] = "0";
          bloque.append(t);
        }
      });
      await document.fonts.ready;
      return { problemas, texto, capturas: textos.join("\n"), bloques: bloques.length };
    },
    {
      json: capturas(rol),
      logo: `data:image/svg+xml;base64,${fs.readFileSync(LOGO).toString("base64")}`,
      version: new Intl.DateTimeFormat("es-CO", { timeZone: "America/Bogota", dateStyle: "long" }).format(new Date()),
      para: g.para,
      minimo: MIN_TEXTO_PX,
      escala: g.escala,
    },
  );
  return { page, informe };
}

function textoDelCodigo() {
  const trozos = [];
  const leer = (carpeta) => {
    for (const e of fs.readdirSync(carpeta, { withFileTypes: true })) {
      const ruta = path.join(carpeta, e.name);
      if (e.isDirectory()) leer(ruta);
      // Las pruebas no cuentan: conservarían el nombre viejo de un botón.
      else if (/\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name)) trozos.push(fs.readFileSync(ruta, "utf8"));
    }
  };
  CODIGO.forEach((c) => leer(path.join(RAIZ, c)));
  return trozos.join("\n");
}

/** El rótulo entero: entre comillas, etiquetas o llaves, nunca como pedazo de una frase más larga. */
function existeEnElCodigo(rotulo, codigo) {
  return rotulo
    .split(/…|\{[^}]*\}/)
    .map((p) => p.trim())
    .filter(Boolean)
    .every((parte) => {
      const literal = parte.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      return new RegExp(`(?<=["'\`>«]\\s*)${literal}(?=\\s*(?:["'\`<{»$]))`).test(codigo);
    });
}

/**
 * Lo mismo que `armar` para un equipo sin navegador, leyendo la fuente como texto. No mide: se queda sin revisar que cada
 * número esté en su paso y que el texto de las capturas se imprima de 10px o más.
 */
function leerFuente(rol) {
  const json = capturas(rol);
  const html = fs.readFileSync(fuente(rol), "utf8").replace(/<!--[\s\S]*?-->/g, "");
  const problemas = [];
  const textos = [];
  for (const [figura] of html.matchAll(/<figure\b[\s\S]*?<\/figure>/g)) {
    const nombre = figura.match(/data-captura="([^"]*)"/)?.[1];
    const alt = figura.match(/\balt="([^"]*)"/)?.[1].trim() ?? "";
    if (!alt) problemas.push(`captura sin texto alternativo: ${nombre}`);
    const datos = json[nombre];
    if (!datos || !fs.existsSync(path.join(GUIAS, rol, "capturas", `${nombre}.png`))) {
      problemas.push(`falta la captura o su JSON: ${nombre}`);
      continue;
    }
    const marcas = (figura.match(/data-marcas="([^"]*)"/)?.[1] ?? "").split(",").filter(Boolean);
    if (marcas.length !== datos.controles.length) {
      problemas.push(`${nombre}: ${marcas.length} números para ${datos.controles.length} controles`);
    }
    textos.push(datos.texto, alt);
  }
  const texto = html.replace(/<[^>]+>/g, " ");
  const bloques = [...html.matchAll(/class="(?:[^"]*\s)?paso(?:\s[^"]*)?"/g)].length;
  return { problemas, texto, capturas: textos.join("\n"), bloques };
}

/** Lo que se lee del PDF de Chromium (sus diccionarios van sin comprimir): páginas, tamaño y destino de cada testigo. */
function leerPdf(ruta) {
  const pdf = fs.readFileSync(ruta, "latin1");
  const paginas = [...pdf.matchAll(/(\d+) 0 obj\s*<<\s*\/Type \/Page\b([\s\S]*?)endobj/g)].map((m) => ({
    id: m[1],
    caja: m[2].match(/\/MediaBox \[([^\]]+)\]/)?.[1].trim().split(/\s+/).map(Number),
  }));
  const destinos = Object.fromEntries(
    [...pdf.matchAll(/\/(bloque-\d+-(?:ini|fin)) \[(\d+) 0 R/g)].map((m) => [m[1], m[2]]),
  );
  return { bytes: fs.statSync(ruta).size, paginas, destinos };
}

async function comprobar(navegador, rol, codigo) {
  const g = ROLES[rol];
  const problemas = [];
  const salida = path.join(GUIAS, g.archivo);
  if (!fs.existsSync(salida)) problemas.push(`falta el PDF ${g.archivo}`);
  if (!fs.existsSync(fuente(rol))) return [...problemas, `falta la fuente ${rol}/guia.html`];

  const { page, informe } = navegador ? await armar(navegador, rol) : { informe: leerFuente(rol) };
  problemas.push(...informe.problemas);
  const todo = `${informe.texto}\n${informe.capturas}`;
  if (CORREO.test(todo)) problemas.push("hay un correo en el texto o en una captura");
  if (CELULAR.test(todo)) problemas.push("hay un celular en el texto o en una captura");
  if (UUID.test(todo)) problemas.push("hay un identificador interno en el texto o en una captura");
  const rotulos = new Set([...informe.texto.matchAll(/«([^«»]+)»/g)].map((m) => m[1].replace(/\s+/g, " ")));
  for (const r of rotulos) if (!existeEnElCodigo(r, codigo)) problemas.push(`«${r}» no existe en la consola ni en la app`);
  await page?.close();

  if (!fs.existsSync(salida)) return problemas;
  const pdf = leerPdf(salida);
  if (pdf.bytes > MAX_BYTES) problemas.push(`${g.archivo} pesa más de 5 MB`);
  if (pdf.paginas.length === 0) problemas.push(`${g.archivo}: no se pudo leer ninguna página`);
  if (pdf.paginas.length > g.maximo) problemas.push(`${g.archivo}: ${pdf.paginas.length} páginas, máximo ${g.maximo}`);
  const esperada = [g.ancho * PT_POR_MM, g.alto * PT_POR_MM];
  if (pdf.paginas.some((p) => !p.caja || esperada.some((lado, i) => Math.abs(p.caja[i + 2] - lado) > 2))) {
    problemas.push(`${g.archivo}: el tamaño de página no es ${g.ancho} × ${g.alto} mm`);
  }
  for (let i = 0; i < informe.bloques; i++) {
    const [ini, fin] = [pdf.destinos[`bloque-${i}-ini`], pdf.destinos[`bloque-${i}-fin`]];
    if (!ini || !fin) problemas.push(`${g.archivo}: no está el bloque ${i + 1} de ${informe.bloques}; genera el PDF de nuevo`);
    else if (ini !== fin) problemas.push(`${g.archivo}: el bloque de pasos ${i + 1} queda partido entre páginas`);
  }
  return problemas;
}

async function generar(navegador, rol) {
  const g = ROLES[rol];
  const { page, informe } = await armar(navegador, rol);
  if (informe.problemas.length === 0) {
    await page.pdf({
      path: path.join(GUIAS, g.archivo),
      preferCSSPageSize: true,
      printBackground: true,
      tagged: true,
      outline: true,
    });
  }
  await page.close();
  return informe.problemas;
}

(async () => {
  const args = process.argv.slice(2);
  const soloComprobar = args[0] === "--comprobar";
  if (soloComprobar) args.shift();
  if (args.length > 1 || (args[0] && !Object.hasOwn(ROLES, args[0]))) uso();
  let roles = args[0] ? [args[0]] : Object.keys(ROLES);
  if (!args[0] && !soloComprobar) roles = roles.filter((r) => fs.existsSync(fuente(r)));
  if (roles.length === 0 || (!soloComprobar && !fs.existsSync(fuente(roles[0])))) {
    console.error("guías: no hay fuente docs/guias/<rol>/guia.html");
    process.exit(1);
  }

  const { chromium } = require("@playwright/test");
  // El job `guardia` de CI no instala navegadores: ahí se comprueba lo que se puede sin él.
  const navegador = await chromium.launch().catch((e) => {
    if (!soloComprobar || !e.message.includes("Executable doesn't exist")) throw e;
    console.log("guías: sin navegador; no se revisa dónde va cada número ni el tamaño del texto de las capturas");
    return null;
  });
  let fallos = 0;
  try {
    const codigo = soloComprobar ? textoDelCodigo() : "";
    for (const rol of roles) {
      const problemas = soloComprobar ? await comprobar(navegador, rol, codigo) : await generar(navegador, rol);
      problemas.forEach((p) => console.error(`${rol}: ${p}`));
      fallos += problemas.length;
      if (problemas.length === 0) console.log(`${rol}: ${soloComprobar ? "sin problemas" : ROLES[rol].archivo}`);
    }
  } finally {
    await navegador?.close();
  }
  process.exitCode = fallos ? 1 : 0;
})().catch((e) => {
  console.error(`guías: ${e.message}`);
  process.exit(1);
});
