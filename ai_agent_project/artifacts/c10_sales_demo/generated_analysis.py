import pandas as pd
import matplotlib.pyplot as plt
import json

# 1. Carga y validación
df = pd.read_csv('ventas.csv')
valid_rows = []
invalid_rows = []

for idx, row in df.iterrows():
    try:
        fecha = pd.to_datetime(row['fecha'])
        cantidad = float(row['cantidad'])
        precio = float(row['precio_unitario'])
        if cantidad < 0 or precio < 0:
            raise ValueError('Valores negativos')
        valid_rows.append({**row.to_dict(), 'facturacion': cantidad * precio, 'fecha_dt': fecha})
    except Exception as e:
        invalid_rows.append({'fila': idx, 'motivo': str(e)})

# 2. Procesamiento
df_valid = pd.DataFrame(valid_rows)

# Evolución mensual
df_valid['mes'] = df_valid['fecha_dt'].dt.to_period('M')
evolucion = df_valid.groupby('mes')['facturacion'].sum()

# Top 5 productos
top_productos = df_valid.groupby('producto')['facturacion'].sum().nlargest(5)

# 3. Guardar resultados
evolucion.plot(kind='line', title='Evolución Mensual de Facturación')
plt.savefig('evolucion_mensual.png')

result = {
    'total_filas': len(df),
    'filas_validas': len(df_valid),
    'filas_invalidas': invalid_rows,
    'top_productos': top_productos.to_dict()
}

with open('analysis_result.json', 'w') as f:
    json.dump(result, f)

with open('informe_ventas.md', 'w') as f:
    f.write(f'# Informe de Ventas\n\n## Resumen\nFilas procesadas: {len(df)}. Válidas: {len(df_valid)}. Inválidas: {len(invalid_rows)}.\n\n## Top 5 Productos\n{top_productos.to_string()}')