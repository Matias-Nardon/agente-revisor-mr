{{ config(materialized='incremental', unique_key='venta_id') }}

select
    venta_id,
    cliente_id,
    fecha,
    importe
from {{ source('tienda', 'ventas') }}
{% if is_incremental() %}
where fecha >= (select max(fecha) from {{ this }})
{% endif %}
