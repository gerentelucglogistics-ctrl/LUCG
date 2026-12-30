import { Aviso, Boton, Campo, EstadoLista, Pestanas } from "@lucg/ui";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { EstadoConsulta, InsigniaClausulaPendiente, LineaSinConexion, SinPermiso } from "../lib/componentes";
import { useCuenta, useEditarCuenta, useFijarClausula, useYo, type CuentaCambios } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { textoEstadoCuenta, textoTipoCuenta, textoUsaConector } from "../lib/etiquetas";
import { ENLACE, textoFallo } from "../lib/textos";
import { TEXTOS_TARIFAS } from "../lib/textosTarifas";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import ContratosCuenta from "./ContratosCuenta";
import TarifasCuenta from "./TarifasCuenta";
import UsuariosCuenta from "./UsuariosCuenta";

const FALLO_GUARDAR = "No pudimos guardar. Revisa la conexión e inténtalo de nuevo.";
/** Tope de la lista en la API (D-13): aquí solo deshabilita «Agregar correo»; la API valida por su cuenta. */
const MAX_CORREOS = 10;
// Un 422 de correos nunca repite el valor: se señala el renglón y se da una instrucción fija (T-2.3-25).
const CORREOS_INVALIDOS = "Revise los correos: cada uno debe ser una dirección válida, sin nombre ni espacios.";
const CORREO_INVALIDO = "Correo no válido.";

type Ficha = NonNullable<ReturnType<typeof useCuenta>["data"]>;

/** Texto de un valor de `contacto` (la API lo entrega como mapa abierto). */
function textoContacto(contacto: Ficha["contacto"], campo: "nombre" | "telefono" | "correo"): string {
  const valor = contacto[campo];
  return typeof valor === "string" ? valor : "";
}

/** Nombre, NIT y contacto de la cuenta: el PATCH lleva solo lo que cambió. */
function FormularioDatos({ cuenta }: { cuenta: Ficha }) {
  const enLinea = useEnLinea();
  // La clave cambia tras cada guardado: una edición nueva no repite la respuesta de la anterior (regla 4).
  const [clave, setClave] = useState(() => crypto.randomUUID());
  const editar = useEditarCuenta(clave);
  const inicial = {
    nombre: cuenta.nombre,
    nit: cuenta.nit ?? "",
    contactoNombre: textoContacto(cuenta.contacto, "nombre"),
    telefono: textoContacto(cuenta.contacto, "telefono"),
    correo: textoContacto(cuenta.contacto, "correo"),
  };
  const [valores, setValores] = useState(inicial);
  const [exito, setExito] = useState(false);
  const campos = editar.error instanceof ErrorApi ? editar.error.campos : {};
  const poner = (cambios: Partial<typeof inicial>) => {
    setExito(false);
    setValores((v) => ({ ...v, ...cambios }));
  };

  const nombre = valores.nombre.trim();
  const cambios: CuentaCambios = {};
  if (nombre !== cuenta.nombre) cambios.nombre = nombre;
  if (valores.nit.trim() !== inicial.nit) cambios.nit = valores.nit.trim() || null;
  if (
    valores.contactoNombre.trim() !== inicial.contactoNombre ||
    valores.telefono.trim() !== inicial.telefono ||
    valores.correo.trim() !== inicial.correo
  ) {
    cambios.contacto = {
      nombre: valores.contactoNombre.trim() || null,
      telefono: valores.telefono.trim() || null,
      correo: valores.correo.trim() || null,
    };
  }
  const hayCambios = Object.keys(cambios).length > 0;

  function guardar() {
    editar.mutate(
      { id: cuenta.id, cambios },
      {
        onSuccess: () => {
          setExito(true);
          setClave(crypto.randomUUID());
        },
      },
    );
  }

  return (
    <form
      className="flex max-w-xl flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (hayCambios && nombre !== "" && enLinea) guardar();
      }}
    >
      <div className="text-sm text-muted">
        {textoTipoCuenta(cuenta.tipo)} · {textoEstadoCuenta(cuenta.estado)}
      </div>
      <Campo etiqueta="Nombre" value={valores.nombre} onChange={(e) => poner({ nombre: e.target.value })} error={campos.nombre} />
      <Campo etiqueta="NIT" value={valores.nit} onChange={(e) => poner({ nit: e.target.value })} error={campos.nit} />
      <Campo etiqueta="Nombre de contacto" value={valores.contactoNombre} onChange={(e) => poner({ contactoNombre: e.target.value })} />
      <Campo etiqueta="Teléfono de contacto" value={valores.telefono} onChange={(e) => poner({ telefono: e.target.value })} />
      <Campo
        etiqueta="Correo de contacto"
        type="email"
        value={valores.correo}
        onChange={(e) => poner({ correo: e.target.value })}
        error={campos["contacto.correo"]}
      />
      <LineaSinConexion />
      {exito ? <Aviso tipo="ok">Datos guardados.</Aviso> : null}
      {editar.isError ? <Aviso tipo="error">{textoFallo(editar.error, FALLO_GUARDAR)}</Aviso> : null}
      <div>
        <Boton type="submit" ocupado={editar.isPending} disabled={!hayCambios || nombre === "" || !enLinea || editar.isPending}>
          Guardar datos
        </Boton>
      </div>
    </form>
  );
}

/** Cláusula de transmisión internacional de un aliado (D-21): lo firmado, o el aviso y el registro si falta. */
function BloqueClausula({ cuenta }: { cuenta: Ficha }) {
  const enLinea = useEnLinea();
  const [clave, setClave] = useState(() => crypto.randomUUID());
  const fijar = useFijarClausula(cuenta.id, clave);
  const [version, setVersion] = useState("");
  const [firmada, setFirmada] = useState("");
  const [exito, setExito] = useState(false);
  const campos = fijar.error instanceof ErrorApi ? fijar.error.campos : {};
  const firmadaCuenta = cuenta.clausula_transmision;

  return (
    <section className="flex max-w-xl flex-col gap-3" aria-labelledby="clausula-titulo">
      <h2 id="clausula-titulo" className="text-lg font-bold text-navy-900">
        Cláusula de transmisión
      </h2>
      {firmadaCuenta ? (
        <p className="text-base text-ink">
          Versión {firmadaCuenta.version}, firmada el {firmadaCuenta.firmada_el}.
        </p>
      ) : (
        <>
          <Aviso tipo="alerta">
            <InsigniaClausulaPendiente />
            <span className="mt-1 block">
              Este aliado aún no tiene registrada la cláusula de transmisión. Regístrala con la versión del texto y la fecha de firma.
            </span>
          </Aviso>
          <Campo etiqueta="Versión" value={version} onChange={(e) => setVersion(e.target.value)} error={campos.version} />
          <Campo
            etiqueta="Firmada el"
            type="date"
            value={firmada}
            onChange={(e) => setFirmada(e.target.value)}
            error={campos.firmada_el}
          />
          <LineaSinConexion />
          {fijar.isError ? <Aviso tipo="error">{textoFallo(fijar.error, FALLO_GUARDAR)}</Aviso> : null}
          <div>
            <Boton
              ocupado={fijar.isPending}
              disabled={version.trim() === "" || firmada === "" || !enLinea || fijar.isPending}
              onClick={() =>
                fijar.mutate(
                  { version: version.trim(), firmada_el: firmada },
                  {
                    onSuccess: () => {
                      setExito(true);
                      setClave(crypto.randomUUID());
                    },
                  },
                )
              }
            >
              Registrar cláusula
            </Boton>
          </div>
        </>
      )}
      {exito ? <Aviso tipo="ok">Cláusula registrada.</Aviso> : null}
    </section>
  );
}

/**
 * Destinatarios del acta de recepción (D-13). El PATCH manda la lista completa y solo ella; la API la valida, quita
 * duplicados y la guarda en minúsculas. Sin `cuentas.editar` se ve en solo lectura.
 */
function BloqueCorreos({ cuenta }: { cuenta: Ficha }) {
  const enLinea = useEnLinea();
  const puedeEditar = useYo().data?.permisos.includes("cuentas.editar") ?? false;
  const [clave, setClave] = useState(() => crypto.randomUUID());
  const editar = useEditarCuenta(clave);
  const [correos, setCorreos] = useState<string[]>(cuenta.correos_notificacion);
  const [exito, setExito] = useState(false);
  const invalido = editar.error instanceof ErrorApi && editar.error.status === 422;
  const campos = editar.error instanceof ErrorApi ? editar.error.campos : {};
  const limpios = correos.map((c) => c.trim()).filter((c) => c !== "");
  const hayCambios = limpios.join("\n") !== cuenta.correos_notificacion.join("\n");
  const cambiar = (siguientes: string[]) => {
    setExito(false);
    editar.reset();
    setCorreos(siguientes);
  };

  return (
    <section className="flex max-w-xl flex-col gap-3" aria-labelledby="correos-titulo">
      <h2 id="correos-titulo" className="text-lg font-bold text-navy-900">
        Correos de notificación
      </h2>
      <p className="text-sm text-muted">
        A estos correos llegan el acta de recepción, el aviso de las devoluciones y, si el contrato lo activa, el reporte diario.
      </p>
      {!puedeEditar ? (
        cuenta.correos_notificacion.length === 0 ? (
          <p className="text-base text-ink">Sin correos de notificación.</p>
        ) : (
          <ul className="flex flex-col gap-1 text-base text-ink">
            {cuenta.correos_notificacion.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        )
      ) : (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (!hayCambios || !enLinea) return;
            editar.mutate(
              { id: cuenta.id, cambios: { correos_notificacion: limpios } },
              {
                onSuccess: (ficha) => {
                  setCorreos(ficha.correos_notificacion);
                  setExito(true);
                  setClave(crypto.randomUUID());
                },
              },
            );
          }}
        >
          {correos.length === 0 ? <p className="text-base text-ink">Sin correos de notificación.</p> : null}
          {correos.map((correo, i) => (
            // Renglones controlados: la posición es la identidad (el texto cambia al escribir).
            <div key={i} className="flex items-start gap-2">
              <div className="flex-1">
                <Campo
                  etiqueta={`Correo ${i + 1}`}
                  type="email"
                  autoComplete="off"
                  value={correo}
                  onChange={(e) => cambiar(correos.map((c, j) => (j === i ? e.target.value : c)))}
                  error={campos[`correos_notificacion.${i}`] === undefined ? undefined : CORREO_INVALIDO}
                />
              </div>
              <Boton
                variante="secundario"
                className="mt-6"
                aria-label={`Quitar correo ${i + 1}`}
                onClick={() => cambiar(correos.filter((_, j) => j !== i))}
              >
                Quitar
              </Boton>
            </div>
          ))}
          <div className="flex flex-wrap gap-2">
            <Boton variante="secundario" disabled={correos.length >= MAX_CORREOS} onClick={() => cambiar([...correos, ""])}>
              Agregar correo
            </Boton>
          </div>
          {correos.length >= MAX_CORREOS ? (
            <p className="text-sm text-muted">Puede registrar hasta {MAX_CORREOS} correos.</p>
          ) : null}
          <LineaSinConexion />
          {exito ? <Aviso tipo="ok">Correos guardados.</Aviso> : null}
          {editar.isError ? (
            <Aviso tipo="error">{invalido ? CORREOS_INVALIDOS : textoFallo(editar.error, FALLO_GUARDAR)}</Aviso>
          ) : null}
          <div>
            <Boton type="submit" ocupado={editar.isPending} disabled={!hayCambios || !enLinea || editar.isPending}>
              Guardar correos
            </Boton>
          </div>
        </form>
      )}
    </section>
  );
}

function PestanaDatos({ cuenta }: { cuenta: Ficha }) {
  return (
    <div className="flex flex-col gap-8">
      <FormularioDatos cuenta={cuenta} />
      <BloqueCorreos cuenta={cuenta} />
      {cuenta.tipo === "ALIADO" ? <BloqueClausula cuenta={cuenta} /> : null}
    </div>
  );
}

/**
 * Ficha de una cuenta (D-05). Nace con la pestaña «Datos»; «Contratos» y «Usuarios» se agregan a `pestanas`
 * desde sus componentes (planes 14 y 15).
 */
export default function Cuenta() {
  const { id = "" } = useParams();
  const { params, poner, conCuenta } = useParamsUrl();
  const consulta = useCuenta(id);
  const veTarifas = useYo().data?.permisos.includes("tarifas.ver") ?? false;

  if (consulta.error instanceof ErrorApi && consulta.error.status === 404) {
    return (
      <EstadoLista
        estado="vacio"
        titulo="No encontramos esa cuenta"
        instruccion="Puede que ya no exista o que el enlace esté mal escrito."
        accion={
          <Link to={`/consola/cuentas${conCuenta}`} className={ENLACE}>
            Volver a cuentas
          </Link>
        }
      />
    );
  }
  if (consulta.error instanceof ErrorApi && consulta.error.status === 403) return <SinPermiso />;

  return (
    <EstadoConsulta consulta={consulta} queCargar="la cuenta">
      {(cuenta) => {
        const pestanas = [
          { valor: "datos", titulo: "Datos", contenido: <PestanaDatos cuenta={cuenta} /> },
          { valor: "contratos", titulo: "Contratos", contenido: <ContratosCuenta cuentaId={cuenta.id} /> },
          ...(veTarifas
            ? [
                {
                  valor: "tarifas",
                  titulo: TEXTOS_TARIFAS.pestana,
                  contenido: <TarifasCuenta key={cuenta.id} cuentaId={cuenta.id} />,
                },
              ]
            : []),
          {
            valor: "usuarios",
            titulo: "Usuarios",
            contenido: <UsuariosCuenta cuentaId={cuenta.id} cuentaActiva={cuenta.estado === "ACTIVA"} />,
          },
        ];
        const valor = pestanas.find((p) => p.valor === params.get("pestana"))?.valor ?? "datos";
        return (
          <div className="flex flex-col gap-4">
            <Link to={`/consola/cuentas${conCuenta}`} className={ENLACE}>
              Volver a cuentas
            </Link>
            <h1 className="text-2xl font-bold wrap-anywhere text-navy-900">{cuenta.nombre}</h1>
            <p className="text-sm text-muted">Usa conector IMILE: {textoUsaConector(cuenta.usa_conector)}</p>
            <Pestanas valor={valor} alCambiar={(v) => poner({ pestana: v === "datos" ? null : v })} pestanas={pestanas} />
          </div>
        );
      }}
    </EstadoConsulta>
  );
}
