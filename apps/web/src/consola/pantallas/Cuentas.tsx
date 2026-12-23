import { Aviso, AreaTexto, Boton, Campo, Casilla, Dialogo, EstadoLista, GrupoOpciones, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { Link } from "react-router-dom";
import { CamposModalidad, type ValoresModalidad } from "../lib/CamposModalidad";
import { EstadoConsulta, InsigniaClausulaPendiente, LineaSinConexion, PieFormulario } from "../lib/componentes";
import {
  useCambiarEstadoCuenta,
  useCrearCuenta,
  useCuentasAdmin,
  useOpcionesContrato,
  type AccionEstado,
  type ContratoEntrada,
  type CuentaEntrada,
  type EstadoCuenta,
  type TipoCuenta,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { MIN_MOTIVO, textoEstadoCuenta, textoTipoCuenta, textoUsaConector } from "../lib/etiquetas";
import { ENLACE, SIN_ACCIONES, TODOS, textoFallo } from "../lib/textos";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";

const TIPOS: TipoCuenta[] = ["ALIADO", "DIRECTO", "OCASIONAL", "TIENDA"];
const ESTADOS: EstadoCuenta[] = ["ACTIVA", "INACTIVA"];
/** Tipos para los que la API exige contrato inicial (D-12); aquí solo se marca el campo como obligatorio. */
const CON_CONTRATO_OBLIGATORIO: TipoCuenta[] = ["OCASIONAL", "TIENDA"];
const FALLO_GUARDAR = "No pudimos guardar. Revisa la conexión e inténtalo de nuevo.";

type Cuenta = NonNullable<ReturnType<typeof useCuentasAdmin>["data"]>[number];

function DialogoNuevaCuenta({ alCerrar, alGuardado }: { alCerrar: () => void; alGuardado: (texto: string) => void }) {
  // Una clave por apertura del diálogo: un doble clic o un reintento no duplica la cuenta (regla 4).
  const [clave] = useState(() => crypto.randomUUID());
  const crear = useCrearCuenta(clave);
  const opciones = useOpcionesContrato();
  const [tipo, setTipo] = useState<TipoCuenta>("ALIADO");
  const [nombre, setNombre] = useState("");
  const [nit, setNit] = useState("");
  const [contactoNombre, setContactoNombre] = useState("");
  const [telefono, setTelefono] = useState("");
  const [correo, setCorreo] = useState("");
  const [conContrato, setConContrato] = useState(false);
  const [desde, setDesde] = useState("");
  const [modalidad, setModalidad] = useState<ValoresModalidad>({ modalidad: "", razonSocial: "", nit: "" });

  const obligatorio = CON_CONTRATO_OBLIGATORIO.includes(tipo);
  const incluyeContrato = obligatorio || conContrato;
  const nombreLimpio = nombre.trim();
  const valido = nombreLimpio !== "" && (!incluyeContrato || (desde !== "" && modalidad.modalidad !== ""));
  const campos = crear.error instanceof ErrorApi ? crear.error.campos : {};

  function guardar() {
    const contacto = {
      nombre: contactoNombre.trim() || undefined,
      telefono: telefono.trim() || undefined,
      correo: correo.trim() || undefined,
    };
    const hayContacto = Object.values(contacto).some((v) => v !== undefined);
    // Las reglas no se piden: la API pone las de ReglasContrato por defecto (D-12).
    const contrato = {
      vigente_desde: desde,
      modalidad_legal: modalidad.modalidad,
      operador_responsable:
        modalidad.modalidad === "SUBCONTRATISTA"
          ? { razon_social: modalidad.razonSocial.trim(), nit: modalidad.nit.trim() }
          : undefined,
    } as ContratoEntrada;
    const entrada: CuentaEntrada = {
      tipo,
      nombre: nombreLimpio,
      nit: nit.trim() || undefined,
      contacto: hayContacto ? contacto : undefined,
      contrato_inicial: incluyeContrato ? contrato : undefined,
    };
    crear.mutate(entrada, { onSuccess: () => alGuardado("Cuenta creada.") });
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo="Nueva cuenta"
      pie={
        <PieFormulario alCerrar={alCerrar} alGuardar={guardar} habilitado={valido} ocupado={crear.isPending} textoGuardar="Crear cuenta" />
      }
    >
      <GrupoOpciones
        etiqueta="Tipo de cuenta"
        valor={tipo}
        alCambiar={(v) => setTipo(v as TipoCuenta)}
        opciones={TIPOS.map((t) => ({ valor: t, texto: textoTipoCuenta(t) }))}
      />
      <Campo etiqueta="Nombre" value={nombre} onChange={(e) => setNombre(e.target.value)} required error={campos.nombre} />
      <Campo etiqueta="NIT" value={nit} onChange={(e) => setNit(e.target.value)} error={campos.nit} />
      <Campo etiqueta="Nombre de contacto" value={contactoNombre} onChange={(e) => setContactoNombre(e.target.value)} />
      <Campo etiqueta="Teléfono de contacto" value={telefono} onChange={(e) => setTelefono(e.target.value)} />
      <Campo etiqueta="Correo de contacto" type="email" value={correo} onChange={(e) => setCorreo(e.target.value)} error={campos["contacto.correo"]} />

      <fieldset className="flex flex-col gap-3 rounded-control border border-line p-3">
        <legend className="px-1 text-sm font-bold text-ink">Contrato inicial con reglas por defecto</legend>
        <Casilla
          etiqueta="Crear con contrato inicial"
          marcada={incluyeContrato}
          alCambiar={setConContrato}
          disabled={obligatorio}
        />
        <p className="text-sm text-muted">
          {obligatorio
            ? "Esta cuenta necesita un contrato desde el primer día. Las reglas por defecto se pueden ajustar después."
            : "Opcional. Las reglas por defecto se pueden ajustar después."}
        </p>
        {incluyeContrato ? (
          <>
            <Campo
              etiqueta="Vigente desde"
              type="date"
              value={desde}
              onChange={(e) => setDesde(e.target.value)}
              required
              error={campos["contrato_inicial.vigente_desde"]}
            />
            <CamposModalidad
              valores={modalidad}
              modalidades={opciones.data?.modalidades ?? []}
              alCambiar={(c) => setModalidad((m) => ({ ...m, ...c }))}
              campos={campos}
              prefijo="contrato_inicial."
            />
          </>
        ) : null}
      </fieldset>
      <LineaSinConexion />
      {crear.isError ? <Aviso tipo="error">{textoFallo(crear.error, FALLO_GUARDAR)}</Aviso> : null}
    </Dialogo>
  );
}

function DialogoEstadoCuenta({
  cuenta,
  accion,
  alCerrar,
  alGuardado,
}: {
  cuenta: Cuenta;
  accion: AccionEstado;
  alCerrar: () => void;
  alGuardado: (texto: string) => void;
}) {
  const [clave] = useState(() => crypto.randomUUID());
  const cambiar = useCambiarEstadoCuenta(clave);
  const [motivo, setMotivo] = useState("");
  const motivoLimpio = motivo.trim();
  const desactivar = accion === "desactivar";

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo={desactivar ? "Desactivar cuenta" : "Reactivar cuenta"}
      descripcion={
        desactivar
          ? "La cuenta no podrá importar ni crear envíos nuevos. Lo que ya está en bodega o en ruta sigue. Sus usuarios perderán el acceso."
          : "La cuenta volverá a poder importar y crear envíos, y sus usuarios recuperarán el acceso."
      }
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={() =>
            cambiar.mutate(
              { id: cuenta.id, accion, motivo: motivoLimpio },
              { onSuccess: () => alGuardado(desactivar ? "Cuenta desactivada." : "Cuenta reactivada.") },
            )
          }
          habilitado={motivoLimpio.length >= MIN_MOTIVO}
          ocupado={cambiar.isPending}
          textoGuardar={desactivar ? "Desactivar" : "Reactivar"}
        />
      }
    >
      <p className="text-base text-ink">{cuenta.nombre}</p>
      <AreaTexto
        etiqueta="Motivo"
        ayuda={`Escribe al menos ${MIN_MOTIVO} caracteres. Queda en la auditoría.`}
        value={motivo}
        onChange={(e) => setMotivo(e.target.value)}
      />
      <LineaSinConexion />
      {cambiar.isError ? <Aviso tipo="error">{textoFallo(cambiar.error, FALLO_GUARDAR)}</Aviso> : null}
    </Dialogo>
  );
}

/** Cuentas de LUCG (D-05): lista con filtros en la URL, alta de los cuatro tipos y desactivación con motivo (D-11). */
export default function Cuentas() {
  const enLinea = useEnLinea();
  const { params, poner, conCuenta } = useParamsUrl();
  const tipo = TIPOS.find((t) => t === params.get("tipo"));
  const estado = ESTADOS.find((e) => e === params.get("estado"));
  const consulta = useCuentasAdmin(tipo, estado);
  const [nueva, setNueva] = useState(false);
  const [cambio, setCambio] = useState<{ cuenta: Cuenta; accion: AccionEstado } | null>(null);
  const [exito, setExito] = useState<string | null>(null);

  const columnas: ColumnaTabla<Cuenta>[] = [
    {
      clave: "nombre",
      titulo: "Nombre",
      celda: (c) => (
        <Link to={`/consola/cuentas/${c.id}${conCuenta}`} className={ENLACE}>
          {c.nombre}
        </Link>
      ),
    },
    { clave: "tipo", titulo: "Tipo", celda: (c) => textoTipoCuenta(c.tipo) },
    { clave: "estado", titulo: "Estado", celda: (c) => textoEstadoCuenta(c.estado) },
    { clave: "contrato", titulo: "Contrato vigente", celda: (c) => (c.contrato_vigente ? "Sí" : "Sin contrato vigente") },
    { clave: "conector", titulo: "Usa conector IMILE", celda: (c) => textoUsaConector(c.usa_conector) },
    {
      clave: "clausula",
      titulo: "Cláusula",
      celda: (c) => (c.tipo !== "ALIADO" ? "—" : c.clausula_pendiente ? <InsigniaClausulaPendiente /> : "Registrada"),
    },
    {
      clave: "acciones",
      titulo: "Acciones",
      celda: (c) => {
        const accion: AccionEstado = c.estado === "ACTIVA" ? "desactivar" : "reactivar";
        return (
          <Boton
            variante="secundario"
            disabled={!enLinea}
            aria-label={(accion === "desactivar" ? "Desactivar " : "Reactivar ") + c.nombre}
            onClick={() => {
              setExito(null);
              setCambio({ cuenta: c, accion });
            }}
          >
            {accion === "desactivar" ? "Desactivar" : "Reactivar"}
          </Boton>
        );
      },
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Cuentas</h1>
        <Boton
          disabled={!enLinea}
          onClick={() => {
            setExito(null);
            setNueva(true);
          }}
        >
          Nueva cuenta
        </Boton>
      </div>
      <div className="grid gap-3 md:grid-cols-2 md:max-w-xl">
        <Selector
          etiqueta="Tipo"
          valor={tipo ?? TODOS}
          alCambiar={(v) => poner({ tipo: v === TODOS ? null : v })}
          opciones={[{ valor: TODOS, texto: "Todos los tipos" }, ...TIPOS.map((t) => ({ valor: t, texto: textoTipoCuenta(t) }))]}
        />
        <Selector
          etiqueta="Estado"
          valor={estado ?? TODOS}
          alCambiar={(v) => poner({ estado: v === TODOS ? null : v })}
          opciones={[{ valor: TODOS, texto: "Todos los estados" }, ...ESTADOS.map((e) => ({ valor: e, texto: textoEstadoCuenta(e) }))]}
        />
      </div>
      {!enLinea ? <p className="text-sm text-ink">{SIN_ACCIONES}</p> : null}
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      <EstadoConsulta consulta={consulta} queCargar="las cuentas">
        {(d) =>
          d.length === 0 ? (
            <EstadoLista
              estado="vacio"
              titulo="Aún no hay cuentas"
              instruccion="Crea la primera cuenta con “Nueva cuenta”."
            />
          ) : (
            <Tabla etiqueta="Cuentas" columnas={columnas} filas={d} claveFila={(c) => c.id} />
          )
        }
      </EstadoConsulta>
      {nueva ? (
        <DialogoNuevaCuenta
          alCerrar={() => setNueva(false)}
          alGuardado={(t) => {
            setExito(t);
            setNueva(false);
          }}
        />
      ) : null}
      {cambio ? (
        <DialogoEstadoCuenta
          cuenta={cambio.cuenta}
          accion={cambio.accion}
          alCerrar={() => setCambio(null)}
          alGuardado={(t) => {
            setExito(t);
            setCambio(null);
          }}
        />
      ) : null}
    </div>
  );
}
