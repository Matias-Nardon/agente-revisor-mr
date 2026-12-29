{{ config(materialized='incremental') }}

select * from {{ source('tienda', 'pagos') }}
