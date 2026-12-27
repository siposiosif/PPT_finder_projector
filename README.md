<div align="center">

# 📽️ PPT Finder & Live Presentation Suite · v2.1.1

[![Release 2.1.1](https://img.shields.io/badge/Release-v2.1.1-6D28D9?style=flat-square&logo=github&logoColor=white)](https://github.com/siposiosif/PPT_finder_projector/releases/tag/2.1.1)
![Windows x64](https://img.shields.io/badge/Windows-x64-0078D4?style=flat-square)
![Optional NVIDIA CUDA support for voice](https://img.shields.io/badge/Voice-NVIDIA%20CUDA-568000?style=flat-square&logo=nvidia&logoColor=white)
[![MIT License](https://img.shields.io/badge/License-MIT-D97706?style=flat-square)](https://github.com/siposiosif/PPT_finder_projector/blob/2.1.1/LICENSE)

**Cântări, Biblie și proiecție într-o singură aplicație pentru Windows.**<br>
Songs, Scripture and live projection in one Windows app.

[![Descarcă pentru Windows · Download for Windows](https://img.shields.io/badge/Download%20for%20Windows-1.95%20GB-078653?style=for-the-badge&logo=github&logoColor=white)](https://github.com/siposiosif/PPT_finder_projector/releases/download/2.1.1/PPT-Finder-Setup.exe)

**[⬇️ Descarcă PPT-Finder-Setup.exe](https://github.com/siposiosif/PPT_finder_projector/releases/download/2.1.1/PPT-Finder-Setup.exe)** · [Ghid în română](https://github.com/siposiosif/PPT_finder_projector/blob/2.1.1/README_RO.txt) · [English guide](#english)

</div>

---

## 🇷🇴 Noutăți în 2.1.1

- **Schimbarea modelului vocal.** Oprește microfonul sau pune redarea pe pauză, alege un model și apasă **Folosește modelul**. Când apare **GPU pregătit**, poți porni din nou transcrierea. Dacă încărcarea eșuează, aplicația încearcă să păstreze sau să reîncarce modelul anterior.
- **Descărcări de pe Hugging Face.** Lipește un link către pagina modelului sau un ID precum `openai/whisper-small` și apasă **Instalează / adaugă**. Aplicația descarcă fișierele necesare pentru un singur format de model. După descărcare, poți folosi modelul și fără internet.

### Funcțiile introduse în 2.1.0

**Știi doar câteva cuvinte dintr-o strofă?** Scrie-le și apasă **Enter**. Dacă două prezentări au același titlu, vezi acum din ce folder provine fiecare. Alege varianta potrivită cu **↑** sau **↓** și apasă din nou **Enter** ca să o deschizi.

- ⚡ **Căutare mai rapidă.** Poți căuta în indexul salvat chiar în timp ce PPT Finder verifică folderele la pornire.
- 📖 **46 de traduceri ale Bibliei.** Rezultatele apar în ordinea relevanței. În traducerea Cornilescu, chiar și `Domnul este pastrul meu` găsește **Psalmii 23:1**.
- 🎙️ **Recunoaștere vocală în aceeași aplicație.** Spune „Ioan trei șaisprezece” pentru a găsi versetul. Tu alegi când îl proiectezi.
- 🖥️ **23 de scurtături în meniul Start.** Deschide **PPT Finder - Launch options** pentru a alege modul de proiecție, controlul PowerPoint sau telecomanda de pe telefon.
- 🔄 **Actualizări la alegere.** Descarcă versiunea nouă, amână până la următoarea pornire sau dezactivează verificările din **Setări**.

### 🚀 Instalare și actualizare

1. Închide PPT Finder, rulează **PPT-Finder-Setup.exe** și apasă **Instalează** sau **Actualizează**.
2. Deschide **PPT Finder** din meniul **Start**. Dacă folosești deja versiunea instalată, îți păstrezi setările și modelele vocale descărcate.
3. La prima utilizare, adaugă folderele cu prezentări în **Setări** și apasă **Reindexează Toate Fișierele**.

> **Important pentru utilizatorii versiunii `2026.12.21.2`**<br>
> Instalează manual versiunea 2.1.1 o singură dată. Dacă treci de la o copie portabilă, transferă manual setările și indexul.

---

<a id="english"></a>

## 🇬🇧 What’s new in 2.1.1

- **Voice model switching.** Stop the microphone or pause playback, choose a model, and select **Use model**. When **GPU ready** appears, you can start transcription again. If loading fails, PPT Finder keeps the previous model available or tries to reload it.
- **Hugging Face downloads.** Paste a model page link or an ID such as `openai/whisper-small` and select **Install / add**. PPT Finder downloads one compatible model format and reuses complete cached files offline. [Voice setup and diagnostics](ppt-finder/app/voice/README.md)

### Features introduced in 2.1.0

**Only remember a line from the chorus?** Type it and press **Enter**. When two presentations share a title, the highlighted folder name tells you which version you’ve found. Pick one with **↑** or **↓** and press **Enter** again to open it.

- ⚡ **Faster local search.** Start searching the saved index while PPT Finder checks your folders in the background.
- 📖 **46 Bible translations.** Search results are ranked by relevance. In the Romanian Cornilescu Bible, even the misspelled `Domnul este pastrul meu` finds **Psalmii 23:1**.
- 🎙️ **Built-in Romanian voice recognition.** Say “Ioan trei șaisprezece” to find John 3:16. You decide when to put it on screen.
- 🖥️ **23 Start menu shortcuts.** Open **PPT Finder - Launch options** to choose a projection mode, control PowerPoint or enable the phone remote.
- 🔄 **Update preferences.** Download a new version, dismiss the prompt until your next launch or turn off checks in **Settings**.

### 🚀 Install or upgrade

1. Close PPT Finder and run **PPT-Finder-Setup.exe**.
2. Open **PPT Finder** from the **Start** menu. Setup keeps your existing installation’s settings and downloaded voice models.
3. On first use, add your presentation folders in **Settings** and select **Reindex**.

> **Upgrading from build `2026.12.21.2`?**<br>
> Run the 2.1.1 installer manually once. If you’re moving from a portable copy, transfer your settings and index manually.

---

## ⚡ Performanță · Search performance

| Căutare locală · Local search | Înainte · Before | **v2.1.0** | Speedup |
| :--- | ---: | ---: | ---: |
| Prima căutare · First request | 176.65 ms | **7.53 ms** | **23×** |
| Căutare repetată · Repeat request | 173.01 ms | **1.11 ms** | **156×** |

Pe un index cu **2.132 de prezentări**, toate cele **12 căutări** au dat aceleași rezultate ca înainte. Timpii mediani includ doar căutarea locală, fără afișarea rezultatelor, căutări online sau pornirea PowerPoint. Viteza depinde de calculator.

The [Windows benchmark](https://github.com/siposiosif/PPT_finder_projector/blob/2.1.0/README.md#verification) returned identical results for **12 queries across 2,132 presentations**. These medians measure local search only. They exclude screen rendering, online searches and PowerPoint startup. Results vary by computer.

<details>
<summary><strong>📖 Exemple de căutare · Bible search examples</strong></summary>

### Biblia Cornilescu

| Scrie · Type | Rezultat · Result |
| :--- | :--- |
| `Ioan` | Ioan 1:1 |
| `Ioan 3` | Ioan 3:1 |
| `Ioan 3 16` / `Ioan 3:16` | **Ioan 3:16** |
| `1 Ioan 4 8` | 1 Ioan 4:8 |
| `1 Corinteni 13:4-8` | 1 Corinteni 13:4 → 13:8 |

</details>

<details>
<summary><strong>🎛️ Cum funcționează proiecția · Live projection workflow</strong></summary>

```mermaid
flowchart TD
    K["Keyboard"] --> F["PPT Finder"]
    V["Romanian voice"] --> F
    F --> S["Song slides"]
    F --> B["Bible passage"]
    S --> T["Project text"]
    B --> T
    S --> P["PowerPoint presentation"]
    R["Phone remote"] -.-> T
    R -.-> P
    T --> A["Audience screen"]
    P --> A
    classDef app fill:#5b21b6,stroke:#7c3aed,color:#fff
    classDef display fill:#046c55,stroke:#059669,color:#fff
    class F app
    class A display
```

</details>

<details>
<summary><strong>🧰 Cerințe · System requirements</strong></summary>

| Funcție · Feature | Română | English |
| :--- | :--- | :--- |
| **PPT Finder** | Windows pe 64 de biți | 64-bit Windows |
| **PowerPoint COM** | Microsoft PowerPoint instalat pe PC | Microsoft PowerPoint desktop app |
| **Telecomandă · Remote** | Telefonul și PC-ul în aceeași rețea locală. Alege **LAN Remote + PowerPoint** și scanează codul QR. | Connect both devices to the same local network. Choose **LAN Remote + PowerPoint** and scan the QR code. |
| **Voce · Voice** | Opțional. Placă NVIDIA cu suport CUDA, câțiva GB de spațiu temporar și internet pentru prima descărcare a modelului. | Optional. A CUDA-capable NVIDIA GPU, several GB of temporary space and internet for the first model download. |

</details>

<details>
<summary><strong>🔍 Verificarea fișierului · Installer verification</strong></summary>

**PPT-Finder-Setup.exe** · 1,952,202,195 bytes · Nesemnat digital / Unsigned installer

**SHA-256**

```text
446f91f06a5d42ae2983e1dd13c0ba30b3f385853d7fcf8806480b179f164930
```

**PowerShell** · Din folderul de descărcare / From the download folder

```powershell
Get-FileHash -LiteralPath .\PPT-Finder-Setup.exe -Algorithm SHA256
```

</details>

---

<div align="center">

**[📋 Modificări · Full changelog](https://github.com/siposiosif/PPT_finder_projector/compare/2.1.0...2.1.1)** &nbsp; · &nbsp; **[💬 Feedback](https://github.com/siposiosif/PPT_finder_projector/issues)** &nbsp; · &nbsp; **[📄 MIT License](https://github.com/siposiosif/PPT_finder_projector/blob/2.1.1/LICENSE)**

</div>
