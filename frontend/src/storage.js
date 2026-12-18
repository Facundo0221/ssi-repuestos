const PREFIJO = 'ssi.';

export function getItem(clave) {
  try {
    return localStorage.getItem(PREFIJO + clave);
  } catch {
    return null;
  }
}

export function setItem(clave, valor) {
  try {
    localStorage.setItem(PREFIJO + clave, valor);
  } catch {
    // Sin storage disponible: la sesion no persiste, pero la app sigue andando.
  }
}

export function removeItem(clave) {
  try {
    localStorage.removeItem(PREFIJO + clave);
  } catch {
    // Idem.
  }
}
