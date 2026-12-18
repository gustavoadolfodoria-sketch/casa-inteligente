# Casa inteligente 3D

Aplicación Flask que integra una vista 3D interactiva de la casa, controles de dos focos y registro de cambios en un contrato de Ethereum Sepolia.

## Inicio

1. Instala dependencias: `python3 -m pip install -r requirements.txt`.
2. Copia `.env.example` a `.env`.
3. Define `PRIVATE_KEY` con una wallet de prueba de Sepolia. La clave no debe estar en el código ni en Git.
4. Define `API_TOKEN` y envíalo como `Authorization: Bearer <token>` desde el dispositivo que registre eventos.
5. Ejecuta `python3 app.py` y abre `http://127.0.0.1:5001/view`.

Si `PRIVATE_KEY` está vacío, la interfaz sigue mostrando la casa y los controles, pero los registros blockchain se deshabilitan.

## API

- `GET /` estado de la aplicación y conexión blockchain.
- `GET /view` página única de control.
- `GET /eventos` historial completo.
- `GET /eventos/count` total de eventos.
- `POST /registrar` registra `{ "dispositivo": "foco1", "estado": "ON" }`.

El endpoint de escritura solo acepta `foco1`/`foco2`, `ON`/`OFF` y timestamps cercanos a la hora actual.

## Despliegue en Vercel

1. Importa el repositorio desde GitHub en Vercel.
2. Selecciona el preset `Other` o `Python` si Vercel lo solicita.
3. En `Project Settings > Environment Variables`, crea estas variables para `Production`, `Preview` y `Development`:

   - `RPC_URL`: `https://ethereum-sepolia-rpc.publicnode.com`
   - `PRIVATE_KEY`: clave nueva de una wallet de prueba de Sepolia
   - `CONTRACT_ADDRESS`: dirección del contrato desplegado
   - `CHAIN_ID`: `11155111`
   - `CASA_ID`: `casa01`
   - `MAX_TX_FEE_WEI`: `1000000000000`
   - `WAIT_FOR_RECEIPT`: `false` para no agotar el tiempo de una función serverless esperando la confirmación

4. No subas `.env` a GitHub. Vercel inyecta esas variables en el servidor durante el despliegue.
5. Despliega y abre `https://tu-proyecto.vercel.app/view`.

La ruta `api/index.py` adapta Flask al runtime serverless de Vercel. Las lecturas funcionan sin `PRIVATE_KEY`; las escrituras requieren una clave válida y saldo de Sepolia ETH para pagar gas.
