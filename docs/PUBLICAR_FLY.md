# Publicar NutriAI en Fly.io (gratis, 24/7)

Con esto la app queda en internet en una dirección fija, por ejemplo `https://nutriai-victor.fly.dev`, encendida aunque tu ordenador esté apagado. El conector de Claude del móvil apunta a esa dirección y ya no hay que volver a configurarlo.

## Lo que cuesta

La configuración (`fly.toml`) usa lo mínimo que ofrece Fly.io:

| Qué | Precio aproximado al mes |
|---|---|
| 1 máquina `shared-cpu-1x` con 256 MB, siempre encendida | ~2,2 $ |
| 1 disco (volumen) de 1 GB para la base de datos | 0,15 $ |
| IPv4 compartida + IPv6 | gratis |
| **Total** | **~2,4 $** |

El plan **Free** de Fly.io regala **5 $ de uso cada mes**, así que no pagas nada. Ojo: para tener esos 5 $ Fly pide **añadir una tarjeta**. No hay un tope duro: si algún día se pasara de 5 $, Fly cobraría la diferencia en vez de apagar la app. Con una sola máquina pequeña no debería pasar; puedes ver el gasto en el panel de Fly (**Billing**).

La app usa unos 70 MB de los 256 MB.

## 1. Instalar flyctl (una vez)

Abre **PowerShell** y pega:

```powershell
iwr https://fly.io/install.ps1 -useb | iex
```

Cierra PowerShell y vuelve a abrirlo. Comprueba que funciona con `fly version`.

## 2. Iniciar sesión (una vez)

```powershell
fly auth login
```

Se abre el navegador: entra con tu cuenta de Fly.io. Si aún no has añadido la tarjeta, hazlo en el panel de Fly (**Billing**) para tener los 5 $ al mes.

## 3. Ir a la carpeta del proyecto con la última versión

```powershell
cd C:\ruta\a\Nutri-ai
git checkout main
git pull
```

## 4. Crear la app y su disco (una vez)

```powershell
fly apps create nutriai-victor
fly volumes create nutri_data --app nutriai-victor --region cdg --size 1 --yes
```

- Si dice que el nombre `nutriai-victor` ya existe, elige otro (por ejemplo `nutriai-victor15`), úsalo en los comandos y cámbialo también en la primera línea `app = ...` de `fly.toml`.
- `cdg` es París, la región más cercana a España.
- Fly avisará de que con un solo disco no hay copia en otra máquina: es normal, la app ya hace una copia de seguridad diaria dentro del disco y Fly guarda instantáneas diarias del volumen.

## 5. Guardar las claves (una vez)

Copia los valores de tu `.env` (no se sube nada de ese archivo):

```powershell
fly secrets set --app nutriai-victor --stage GOOGLE_CLIENT_ID="tu-id.apps.googleusercontent.com" GROQ_API_KEY="tu-clave-de-groq"
```

Si no usas Groq, quita la parte `GROQ_API_KEY=...`.

La clave con la que la app firma las sesiones (`jwt_secret.key`) **no hace falta**: la app la crea sola la primera vez y la guarda en el disco, así que se mantiene entre versiones.

## 6. Publicar

```powershell
fly deploy --app nutriai-victor --ha=false
```

Tarda unos minutos la primera vez. Al acabar, abre `https://nutriai-victor.fly.dev` (o `fly apps open`).

## 7. Permitir la dirección en Google (una vez)

1. Entra en [Google Cloud Console → Credenciales](https://console.cloud.google.com/apis/credentials).
2. Abre tu **ID de cliente de OAuth** (tipo *Aplicación web*).
3. En **Orígenes de JavaScript autorizados** pulsa **Añadir URI** y pega `https://nutriai-victor.fly.dev` (sin `/` al final).
4. **Guardar** y espera unos minutos.

No hace falta tocar los *URI de redireccionamiento*. Mientras la app de Google esté en modo *Prueba*, solo podrán entrar las cuentas que tengas como usuarios de prueba (tú y Oscar).

## 8. Conectar Claude a la dirección fija

1. Entra en `https://nutriai-victor.fly.dev` con Google y rellena el cuestionario (es una base de datos nueva, ver el paso opcional de abajo).
2. **Perfil** → **Conectar con Claude** → **Copiar**. Será `https://nutriai-victor.fly.dev/mcp`.
3. En [claude.ai](https://claude.ai) → **Ajustes → Conectores**: si tenías el conector NutriAI del túnel, elimínalo. Pulsa **Añadir conector personalizado**, nombre `NutriAI`, pega la URL y pulsa **Conectar** → **Permitir**.

Desde ese momento funciona también en la app de Claude del móvil, con el ordenador apagado.

## Opcional: subir tus datos actuales

La app en Fly empieza con la base de datos vacía. Si quieres llevarte lo que tienes en el ordenador, justo después del paso 6 y **antes de usarla**:

```powershell
fly ssh console --app nutriai-victor -C "rm /data/nutri_ai.db"
fly ssh sftp shell --app nutriai-victor
```

Dentro de esa consola escribe `put nutri_ai.db /data/nutri_ai.db` y luego `exit`. Después:

```powershell
fly apps restart nutriai-victor
```

## Actualizar la app cuando haya cambios

```powershell
git pull
fly deploy --app nutriai-victor --ha=false
```

Los datos no se pierden: viven en el disco `/data`, no en la imagen.

## Si algo falla

- **Ver los registros:** `fly logs --app nutriai-victor`
- **Estado de la máquina:** `fly status --app nutriai-victor` (debe haber **una** máquina `started`).
- **Si `fly deploy` creó dos máquinas:** `fly scale count 1 --app nutriai-victor`
- **El botón de Google no aparece o da error:** falta el paso 7, el `GOOGLE_CLIENT_ID` está mal (paso 5) o Google aún no lo ha aplicado.
- **Ver lo que gastas:** panel de Fly.io → **Billing**.
