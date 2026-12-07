import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";

/** Renderiza con consultas sin reintentos y un enrutador en memoria (solo pruebas). */
export function renderConConsulta(ui: ReactElement, { ruta = "/" }: { ruta?: string } = {}) {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return {
    cliente,
    ...render(
      <QueryClientProvider client={cliente}>
        <MemoryRouter initialEntries={[ruta]}>{ui}</MemoryRouter>
      </QueryClientProvider>,
    ),
  };
}
