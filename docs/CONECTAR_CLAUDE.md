# Conectar NutriAI con Claude

Con esto le dices a Claude (web, escritorio o móvil) cosas como *«me he comido 200 g de arroz blanco cocido y 150 g de pechuga de pollo a la plancha en la comida»* y lo apunta solo en tu Diario. También puede decirte lo que llevas hoy y lo que te falta para tus macros, o borrar algo que se apuntó mal.

La app tiene un **servidor MCP** en `/mcp` (el sistema con el que Claude se conecta a otras apps). Claude tiene que poder llegar a él desde internet, así que mientras la app corra en tu ordenador hace falta un **túnel**. Aquí se usa Cloudflare Tunnel, que es gratis y no necesita cuenta.

> Claude solo puede apuntar cosas mientras tu ordenador, la app y el túnel están encendidos.

## Lo que necesitas

- La app funcionando en tu ordenador con el inicio de sesión de Google (`GOOGLE_CLIENT_ID` en `.env`).
- Una cuenta de Claude en la que puedas añadir conectores personalizados.

## 1. Instalar cloudflared (solo la primera vez)

En PowerShell:

```powershell
winget install --id Cloudflare.cloudflared
```

Cierra PowerShell y ábrelo otra vez para que encuentre el comando. Compruébalo con `cloudflared --version`.

## 2. Arrancar la app

```powershell
cd C:\ruta\a\nutri-ai
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

La primera vez que arranques esta versión se crea `jwt_secret.key` (la clave con la que la app firma las sesiones, ver *Seguridad*). Tendrás que volver a entrar con Google una vez.

## 3. Abrir el túnel

En **otra** ventana de PowerShell (deja la de la app abierta):

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

Al cabo de unos segundos sale un recuadro con una dirección como `https://palabras-al-azar.trycloudflare.com`. Esa es la dirección pública de tu app: cópiala.

## 4. Permitir esa dirección en Google

El botón de Google solo funciona en las direcciones que tú autorices:

1. Entra en [Google Cloud Console → Credenciales](https://console.cloud.google.com/apis/credentials).
2. Abre tu **ID de cliente de OAuth** (el de tipo *Aplicación web* que usa NutriAI).
3. En **Orígenes de JavaScript autorizados** pulsa **Añadir URI** y pega la dirección del túnel, sin `/` al final (`https://palabras-al-azar.trycloudflare.com`).
4. **Guardar**. Google puede tardar unos minutos en aplicarlo.

No hace falta tocar los *URI de redireccionamiento*.

## 5. Copiar la URL del conector

1. Abre la dirección del túnel en el navegador y entra con Google.
2. Ve a tu **Perfil** (botón de la cabecera) → tarjeta **Conectar con Claude** → **Copiar**.

La URL es la del túnel terminada en `/mcp`, por ejemplo `https://palabras-al-azar.trycloudflare.com/mcp`.

## 6. Añadir el conector en Claude

1. En [claude.ai](https://claude.ai) ve a **Ajustes → Conectores** y pulsa **Añadir conector personalizado**.
2. Nombre: `NutriAI`. URL: la que copiaste. Pulsa **Añadir**.
3. Pulsa **Conectar**. Se abre la pantalla **Conectar con Claude** de NutriAI: pulsa **Permitir como tu-correo** (o entra con Google) y vuelves a Claude ya conectado.

Los conectores que añades en la web también aparecen en la app de escritorio y en la del móvil.

## 7. Usarlo

En un chat nuevo comprueba que NutriAI está activado (en el menú de herramientas/conectores del chat) y escribe, por ejemplo:

- «Me he comido 200 g de arroz blanco cocido y 150 g de pechuga de pollo a la plancha en la comida»
- «En el desayuno 80 g de copos de avena y un plátano de 120 g»
- «¿Cuánta proteína me falta hoy?»
- «Borra el arroz de la comida de hoy»
- «Ayer cené una pizza de restaurante, unas 900 kcal» (Claude estima los macros si el alimento no está en NutriAI)

La primera vez Claude te pedirá permiso para usar cada herramienta; puedes darle permiso siempre.

### Qué puede hacer Claude

| Herramienta | Para qué |
|---|---|
| `registrar_alimentos` | Apunta uno o varios alimentos con sus gramos en una comida del plan (Desayuno, Comida, Cena...) y en el día que digas (hoy por defecto). Los macros salen de la base de NutriAI, tu despensa o tus recetas (por raciones). Si el nombre es ambiguo («arroz»), Claude ve las opciones y elige o te pregunta. Si falla algo no se apunta nada. |
| `resumen_dia` | Lo que llevas ese día por comidas, tu objetivo según el plan del día y lo que te falta. |
| `buscar_alimento` | Busca alimentos y recetas con sus valores por 100 g o por ración. |
| `eliminar_registro` | Borra un alimento apuntado (para corregir errores). |
| `guardar_en_despensa` | Guarda alimentos en tu despensa (por 100 g o por unidad) sin apuntar nada en el Diario. |
| `ver_platos` | Tus platos con sus macros por ración y sus ingredientes. |
| `crear_plato` | Guarda un plato nuevo en Platos: con sus ingredientes y cantidades (los macros se suman; lo que no estaba en tu despensa se guarda ahí) o con sus macros a mano (con tres valores calcula el cuarto). Si las cantidades son para varias raciones, lo guarda por ración. No apunta nada en el Diario. |
| `editar_plato` | Cambia un plato: nombre, cantidad de un ingrediente, añadir o quitar ingredientes, la lista entera, macros, descripción o pasos. Lo ya apuntado en el Diario no cambia. |
| `eliminar_plato` | Borra un plato (Claude te lo confirma antes). |

Por ejemplo: «guárdame lo que hemos hecho como plato *Ñoquis con pollo y tomate*» o «en los ñoquis pon 150 g de pollo en vez de 200».

Claude solo ve y cambia **tu** Diario y tus platos: el acceso va unido a la cuenta con la que pulsas *Permitir*.

## Cada vez que reinicies el túnel

Con el túnel rápido (`trycloudflare.com`) la dirección **cambia cada vez** que vuelves a lanzar `cloudflared`. Entonces:

1. Añade la nueva dirección en Google (paso 4).
2. En Claude, elimina el conector NutriAI y añádelo con la nueva URL (pasos 5 y 6).

Para tener siempre la misma dirección hace falta un dominio propio gestionado en Cloudflare y un túnel con nombre (`cloudflared tunnel login`, `cloudflared tunnel create nutriai`, `cloudflared tunnel route dns nutriai nutri.tudominio.com`, `cloudflared tunnel run --url http://127.0.0.1:8000 nutriai`). O publicar la app en un servidor: ver [PUBLICAR_FLY.md](PUBLICAR_FLY.md) (Fly.io, gratis y encendida 24/7).

Si la URL pública de la app no se detecta bien (por ejemplo, detrás de otro proxy), puedes fijarla en `.env` con `PUBLIC_URL=https://tu-direccion`.

## Seguridad

- Mientras el túnel está abierto, cualquiera con la dirección puede ver la pantalla de entrada, pero todos los datos siguen exigiendo iniciar sesión con Google y cada usuario solo ve los suyos. Cierra el túnel (Ctrl+C) cuando no lo necesites.
- La app ya no firma las sesiones con una clave fija del código: usa `JWT_SECRET` del `.env` o, si no hay, genera una aleatoria en `jwt_secret.key` (no se sube a git). No compartas ese archivo.
- Los permisos de Claude duran 1 hora y se renuevan solos durante 90 días. Para quitárselos, elimina el conector en Claude. Eliminar tu cuenta de NutriAI también los borra.

## Problemas frecuentes

- **Claude dice que no puede llegar al servidor MCP**: la app o el túnel están apagados, o la URL es de un túnel anterior. Comprueba que la dirección abre la app en el navegador.
- **El botón de Google da error o no aparece en la dirección del túnel**: falta el paso 4 o Google aún no lo ha aplicado (espera unos minutos).
- **«Cliente desconocido: vuelve a añadir el conector en Claude»**: borraste `nutri_ai.db` o cambiaste de dirección. Elimina el conector en Claude y añádelo de nuevo.
- **Claude no usa NutriAI**: comprueba que el conector está activado en ese chat o díselo: «apúntalo en NutriAI».
