const dinero = new Intl.NumberFormat('es-AR', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  useGrouping: 'always', // es-AR omite el punto en 4 cifras ("8950,00"): se fuerza "8.950,00"
});
const dineroEntero = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 0, useGrouping: 'always' });
const cantidad = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 3 });

export function money(valor) {
  return '$' + dinero.format(Number(valor));
}

export function moneyEntero(valor) {
  return '$' + dineroEntero.format(Number(valor));
}

export function qty(valor) {
  return cantidad.format(Number(valor));
}

export function plural(n, uno, varios) {
  return `${n} ${n === 1 ? uno : varios}`;
}
