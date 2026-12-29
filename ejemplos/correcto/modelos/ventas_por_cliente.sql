select
    cliente_id,
    sum(importe) as importe_total
from {{ ref('ventas_diarias') }}
group by cliente_id
