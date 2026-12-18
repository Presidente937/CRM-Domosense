import streamlit as st
import pandas as pd
import bcrypt
from sqlalchemy import create_engine, text
from datetime import datetime, timedelta, time
from st_keyup import st_keyup
from streamlit_calendar import calendar

# CONFIGURAZIONE SUPABASE
DATABASE_URL = st.secrets["DATABASE_URL"]

# Forziamo l'uso del driver psycopg2
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

@st.cache_resource
def ottieni_engine():
    return create_engine(
        DATABASE_URL, 
        pool_size=10, 
        max_overflow=20, 
        pool_pre_ping=True
    )

engine = ottieni_engine()

st.set_page_config(page_title="Domosense CRM", layout="wide")

# Inizializzazione delle variabili di stato (Session State)
if "contact_form_version" not in st.session_state:
    st.session_state.contact_form_version = 0
if "activity_form_version" not in st.session_state:
    st.session_state.activity_form_version = 0
if "appointment_form_version" not in st.session_state:
    st.session_state.appointment_form_version = 0
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
if "user_id" not in st.session_state:
    st.session_state.user_id = None
if "username" not in st.session_state:
    st.session_state.username = ""
if "puo_vedere_tutti" not in st.session_state:
    st.session_state.puo_vedere_tutti = False
if "messaggio_successo_contatto" not in st.session_state:
    st.session_state.messaggio_successo_contatto = None
if "messaggio_successo_attivita" not in st.session_state:
    st.session_state.messaggio_successo_attivita = None
if "messaggio_successo_appuntamento" not in st.session_state:
    st.session_state.messaggio_successo_appuntamento = None
if "chiave_griglia_contatti" not in st.session_state:
    st.session_state.chiave_griglia_contatti = 0
if "chiave_griglia_scadenze" not in st.session_state:
    st.session_state.chiave_griglia_scadenze = 0
if "avviso_scadute_mostrato" not in st.session_state:
    st.session_state.avviso_scadute_mostrato = False
if "vai_a_scadute" not in st.session_state:
    st.session_state.vai_a_scadute = False
if "chiave_griglia_overdue" not in st.session_state:
    st.session_state.chiave_griglia_overdue = 0
if "chiave_calendario" not in st.session_state:
    st.session_state.chiave_calendario = 0

OPZIONI_PROVENIENZA = ["Social", "BNI", "Fiere/Eventi in presenza", "Contatto personale", "Altro"]
OPZIONI_MODALITA = ["In presenza", "Videochiamata", "Telefonata", "Email/Messaggio"]
OPZIONI_STEP = [
    "Primo Contatto",
    "Appuntamento Conoscitivo",
    "Invio Offerta",
    "Follow-Up",
    "Chiusura/Firma Contratto"
]
OPZIONI_STATO_APPUNTAMENTO = ["Programmato", "Svolto", "Rimandato / Annullato"]

# Funzione per convertire in sicurezza gli orari letti dal DB
def parse_ora(val):
    if isinstance(val, pd.Timedelta):
        tot_sec = int(val.total_seconds())
        return (datetime.min + timedelta(seconds=tot_sec)).time()
    if hasattr(val, "hour"):
        return val
    return pd.to_datetime(str(val)).time()

# Funzione per eseguire query di scrittura in sicurezza
def esegui_query(query, params=None):
    try:
        with engine.begin() as conn:
            conn.execute(text(query), params or {})
        return True
    except Exception as e:
        st.error(f"⚠️ Si è verificato un errore durante il salvataggio: {e}")
        return False

# Funzioni di reset da passare ai dialog
def reset_chiave_contatti():
    st.session_state.chiave_griglia_contatti += 1

def reset_chiave_overdue():
    st.session_state.chiave_griglia_overdue += 1

def reset_chiave_calendario():
    st.session_state.chiave_calendario += 1

@st.cache_data(ttl=300)
def leggi_query(query, params=None):
    with engine.connect() as conn:
        return pd.read_sql_query(text(query), conn, params=params or {})

@st.cache_data(ttl=600)
def get_mappa_utenti():
    tutti_utenti = leggi_query("SELECT id, username FROM utenti")
    return dict(zip(tutti_utenti['username'], tutti_utenti['id']))

@st.cache_data(ttl=60)
def get_kpi_metrics(uid, mostra_tutti):
    if mostra_tutti:
        tot_c = leggi_query("SELECT COUNT(*) as tot FROM contatti").iloc[0]['tot']
        tot_df = leggi_query("SELECT COUNT(*) as tot FROM attivita WHERE stato = 'Da fare'").iloc[0]['tot']
        tot_contr = leggi_query("""
            SELECT COUNT(*) as tot
            FROM appuntamenti
            WHERE contratto_firmato = TRUE
              AND data_appuntamento >= DATE_TRUNC('month', CURRENT_DATE)::date
              AND data_appuntamento < (DATE_TRUNC('month', CURRENT_DATE) + INTERVAL '1 month')::date
        """).iloc[0]['tot']
        tot_comm = leggi_query("""
            SELECT COALESCE(SUM(commissione), 0) as tot
            FROM appuntamenti
            WHERE contratto_firmato = TRUE
              AND data_appuntamento >= DATE_TRUNC('month', CURRENT_DATE)::date
              AND data_appuntamento < (DATE_TRUNC('month', CURRENT_DATE) + INTERVAL '1 month')::date
        """).iloc[0]['tot']
    else:
        tot_c = leggi_query("SELECT COUNT(*) as tot FROM contatti WHERE utente_id = :uid", {"uid": uid}).iloc[0]['tot']
        tot_df = leggi_query("""
            SELECT COUNT(*) as tot 
            FROM attivita a 
            JOIN contatti c ON a.contatto_id = c.id 
            WHERE c.utente_id = :uid AND a.stato = 'Da fare'
        """, {"uid": uid}).iloc[0]['tot']
        tot_contr = leggi_query("""
            SELECT COUNT(*) as tot
            FROM appuntamenti
            WHERE utente_id = :uid
              AND contratto_firmato = TRUE
              AND data_appuntamento >= DATE_TRUNC('month', CURRENT_DATE)::date
              AND data_appuntamento < (DATE_TRUNC('month', CURRENT_DATE) + INTERVAL '1 month')::date
        """, {"uid": uid}).iloc[0]['tot']
        tot_comm = leggi_query("""
            SELECT COALESCE(SUM(commissione), 0) as tot
            FROM appuntamenti
            WHERE utente_id = :uid
              AND contratto_firmato = TRUE
              AND data_appuntamento >= DATE_TRUNC('month', CURRENT_DATE)::date
              AND data_appuntamento < (DATE_TRUNC('month', CURRENT_DATE) + INTERVAL '1 month')::date
        """, {"uid": uid}).iloc[0]['tot']
    return tot_c, tot_df, tot_contr, float(tot_comm)

# Finestre modali di conferma eliminazione
@st.dialog("Conferma Eliminazione Contatto")
def conferma_eliminazione_dialog(contatto_id, nome_completo):
    st.warning(f"Sei sicuro di voler eliminare definitivamente **{nome_completo}**?")
    col_conferma, col_annulla = st.columns(2)
    with col_conferma:
        if st.button("Sì, elimina", type="primary", use_container_width=True):
            esegui_query("DELETE FROM contatti WHERE id = :id", {"id": int(contatto_id)})
            st.cache_data.clear()
            st.success("Contatto eliminato!")
            st.rerun()
    with col_annulla:
        if st.button("Annulla", use_container_width=True): 
            st.rerun()

@st.dialog("Conferma Eliminazione Attività")
def conferma_eliminazione_attivita_dialog(attivita_id, descrizione_breve):
    st.warning(f"Sei sicuro di voler eliminare l'attività: **\"{descrizione_breve}\"**?")
    col_conferma, col_annulla = st.columns(2)
    with col_conferma:
        if st.button("Sì, elimina", type="primary", use_container_width=True):
            esegui_query("DELETE FROM attivita WHERE id = :id", {"id": int(attivita_id)})
            st.cache_data.clear()
            st.success("Attività eliminata!")
            st.rerun()
    with col_annulla:
        if st.button("Annulla", use_container_width=True): 
            st.rerun()

@st.dialog("🚨 Attività Scadute!")
def conferma_scadute_dialog(num_scadute):
    st.warning(f"Attenzione! Hai **{num_scadute}** attività scadute che richiedono la tua attenzione.")
    if st.button("Gestisci Attività Scadute", type="primary", use_container_width=True):
        st.session_state.avviso_scadute_mostrato = True
        st.session_state.vai_a_scadute = True
        st.rerun()

@st.dialog("⚙️ Gestione Attività Scaduta", on_dismiss=reset_chiave_overdue)
def gestione_attivita_scaduta_dialog(id_att, riga_att, is_owner):
    st.subheader(f"Contatto: {riga_att['Contatto']}")
    if pd.notna(riga_att['Azienda']) and riga_att['Azienda']:
        st.caption(f"Azienda: {riga_att['Azienda']}")
    
    if is_owner:
        with st.form(f"dialog_form_modifica_overdue_{id_att}"):
            nuova_desc = st.text_area("Descrizione *", value=riga_att["Attività"], key=f"dialog_desc_overdue_{id_att}")
            nuova_data = st.date_input("Nuova Data Scadenza", datetime.today(), format="DD/MM/YYYY", key=f"dialog_date_overdue_{id_att}")
            stati_possibili = ["Da fare", "In corso", "Completata"]
            nuovo_stato = st.selectbox("Stato", stati_possibili, index=stati_possibili.index(riga_att["Stato"]), key=f"dialog_stato_overdue_{id_att}")
            
            if st.form_submit_button("💾 Salva Modifiche", use_container_width=True):
                if nuova_desc.strip():
                    esegui_query(
                        "UPDATE attivita SET descrizione=:desc, data_scadenza=:scad, stato=:stato WHERE id=:id",
                        {"desc": nuova_desc, "scad": nuova_data, "stato": nuovo_stato, "id": int(id_att)}
                    )
                    st.cache_data.clear()
                    st.success("Attività aggiornata!")
                    st.rerun()
        
        st.write("---")
        if st.button("🗑️ Elimina definitivamente questa attività", type="primary", use_container_width=True, key=f"btn_modal_del_overdue_{id_att}"):
            esegui_query("DELETE FROM attivita WHERE id = :id", {"id": int(id_att)})
            st.cache_data.clear()
            st.success("Attività eliminata!")
            st.rerun()
    else:
        st.info(f"🔒 Questa attività è assegnata a **{riga_att['Assegnato a']}**. Puoi visualizzarla ma non puoi modificarla o eliminarlo.")

@st.dialog("📆 Gestione Appuntamento", on_dismiss=reset_chiave_calendario)
def gestione_appuntamento_dialog(dati_app, is_owner):
    id_app = int(dati_app["id"])
    st.subheader(f"👤 {dati_app['Contatto']}")
    if pd.notna(dati_app["Azienda"]) and dati_app["Azienda"]:
        st.caption(f"Azienda: {dati_app['Azienda']}")
    st.caption(f"Assegnato a: **{dati_app['Assegnato a']}**")
    
    prezzo_att = float(dati_app["prezzo_contratto"]) if pd.notna(dati_app.get("prezzo_contratto")) else 0.0
    comm_att = float(dati_app["commissione"]) if pd.notna(dati_app.get("commissione")) else 0.0
    
    if bool(dati_app["contratto_firmato"]):
        st.success(f"🏆 Contratto Firmato | Prezzo: **€ {prezzo_att:,.2f}** | Commissione utente (15%): **€ {comm_att:,.2f}**")
    
    data_corrente = pd.to_datetime(dati_app["data_appuntamento"]).date()
    ora_ini_corrente = parse_ora(dati_app["ora_inizio"])
    ora_fin_corrente = parse_ora(dati_app["ora_fine"])
    
    if is_owner:
        with st.form(f"dialog_form_appuntamento_{id_app}"):
            col_d1, col_d2, col_d3 = st.columns(3)
            with col_d1:
                nuova_data = st.date_input("Data *", value=data_corrente, format="DD/MM/YYYY", key=f"app_data_{id_app}")
            with col_d2:
                nuova_ora_ini = st.time_input("Ora Inizio *", value=ora_ini_corrente, step=900, key=f"app_oini_{id_app}")
            with col_d3:
                nuova_ora_fin = st.time_input("Ora Fine *", value=ora_fin_corrente, step=900, key=f"app_ofin_{id_app}")
            
            col_s1, col_s2, col_s3 = st.columns(3)
            with col_s1:
                idx_mod = OPZIONI_MODALITA.index(dati_app["modalita"]) if dati_app["modalita"] in OPZIONI_MODALITA else 0
                nuova_mod = st.selectbox("Modalità", OPZIONI_MODALITA, index=idx_mod, key=f"app_mod_{id_app}")
            with col_s2:
                idx_step = OPZIONI_STEP.index(dati_app["step_comunicazione"]) if dati_app["step_comunicazione"] in OPZIONI_STEP else 0
                nuovo_step = st.selectbox("Step Comunicazione", OPZIONI_STEP, index=idx_step, key=f"app_step_{id_app}")
            with col_s3:
                idx_stato = OPZIONI_STATO_APPUNTAMENTO.index(dati_app["stato"]) if dati_app["stato"] in OPZIONI_STATO_APPUNTAMENTO else 0
                nuovo_stato = st.selectbox("Stato", OPZIONI_STATO_APPUNTAMENTO, index=idx_stato, key=f"app_stato_{id_app}")
            
            col_c1, col_c2 = st.columns(2)
            with col_c1:
                nuovo_contratto = st.checkbox(
                    "🏆 Contratto Firmato",
                    value=bool(dati_app["contratto_firmato"]),
                    key=f"app_contr_{id_app}"
                )
            with col_c2:
                nuovo_prezzo = st.number_input(
                    "💶 Prezzo pagato dal contatto (€)",
                    min_value=0.0,
                    value=prezzo_att,
                    step=50.0,
                    format="%.2f",
                    key=f"app_prezzo_{id_app}",
                    help="La commissione del 15% viene calcolata automaticamente al salvataggio se 'Contratto Firmato' è attivo."
                )
            
            nuove_note = st.text_area(
                "Note / Resoconto incontro",
                value=dati_app["note"] if pd.notna(dati_app["note"]) else "",
                key=f"app_note_{id_app}"
            )
            
            if st.form_submit_button("💾 Salva Modifiche", use_container_width=True):
                if nuova_ora_fin <= nuova_ora_ini:
                    st.error("⚠️ L'ora di fine deve essere successiva all'ora di inizio.")
                elif nuovo_contratto and nuovo_prezzo <= 0:
                    st.error("⚠️ Inserisci il prezzo pagato dal contatto (maggiore di 0 €).")
                else:
                    prezzo_finale = round(float(nuovo_prezzo), 2) if nuovo_contratto else 0.0
                    comm_finale = round(prezzo_finale * 0.15, 2) if nuovo_contratto else 0.0
                    esegui_query(
                        """
                        UPDATE appuntamenti
                        SET data_appuntamento=:d, ora_inizio=:oi, ora_fine=:of, modalita=:m,
                            step_comunicazione=:step, stato=:stato, contratto_firmato=:cf,
                            prezzo_contratto=:prezzo, commissione=:comm, note=:n
                        WHERE id=:id
                        """,
                        {
                            "d": nuova_data,
                            "oi": nuova_ora_ini,
                            "of": nuova_ora_fin,
                            "m": nuova_mod,
                            "step": nuovo_step,
                            "stato": nuovo_stato,
                            "cf": nuovo_contratto,
                            "prezzo": prezzo_finale,
                            "comm": comm_finale,
                            "n": nuove_note.strip(),
                            "id": id_app
                        }
                    )
                    st.cache_data.clear()
                    st.session_state.chiave_calendario += 1
                    st.success("Appuntamento aggiornato!")
                    st.rerun()
        
        st.write("---")
        if st.button("🗑️ Elimina definitivamente questo appuntamento", type="primary", use_container_width=True, key=f"btn_del_app_{id_app}"):
            esegui_query("DELETE FROM appuntamenti WHERE id = :id", {"id": id_app})
            st.cache_data.clear()
            st.session_state.chiave_calendario += 1
            st.success("Appuntamento eliminato!")
            st.rerun()
    else:
        st.info(f"🔒 Questo appuntamento è assegnato a **{dati_app['Assegnato a']}**. Puoi visualizzarlo ma non puoi modificarlo o eliminarla.")
        st.write(f"**Data:** {data_corrente.strftime('%d/%m/%Y')} | **Orario:** {ora_ini_corrente.strftime('%H:%M')} - {ora_fin_corrente.strftime('%H:%M')}")
        st.write(f"**Modalità:** {dati_app['modalita']} | **Step:** {dati_app['step_comunicazione']} | **Stato:** {dati_app['stato']}")
        if pd.notna(dati_app["note"]) and str(dati_app["note"]).strip():
            st.text_area("Note / Resoconto", value=dati_app["note"], disabled=True, key=f"app_note_ro_{id_app}")

@st.dialog("⚙️ Gestione Contatto", on_dismiss=reset_chiave_contatti)
def gestione_contatto_dialog(info_contatto):
    contatto_id = info_contatto["ID"]
    nome_completo = f"{info_contatto['Nome']} {info_contatto['Cognome']}"
    
    st.subheader(f"👤 {nome_completo}")
    if pd.notna(info_contatto['Azienda']) and info_contatto['Azienda']:
        st.caption(f"Azienda: {info_contatto['Azienda']}")
    if info_contatto['Contratto'] == "✅ Firmato":
        st.success("🏆 Contratto Firmato con questo contatto")
    
    dict_utenti = get_mappa_utenti()
    
    with st.form(f"dialog_modifica_contatto_{contatto_id}"):
        col_m1, col_m2 = st.columns(2)
        with col_m1:
            nuovo_nome = st.text_input("Nome *", value=info_contatto['Nome'], key=f"dialog_nome_{contatto_id}")
            nuovo_cognome = st.text_input("Cognome *", value=info_contatto['Cognome'], key=f"dialog_cognome_{contatto_id}")
            nuovo_ruolo = st.text_input("Ruolo / Lavoro", value=info_contatto['Ruolo'] if pd.notna(info_contatto['Ruolo']) else "", key=f"dialog_ruolo_{contatto_id}")
            nuova_azienda = st.text_input("Azienda", value=info_contatto['Azienda'] if pd.notna(info_contatto['Azienda']) else "", key=f"dialog_azienda_{contatto_id}")
        with col_m2:
            nuova_email = st.text_input("Email", value=info_contatto['Email'] if pd.notna(info_contatto['Email']) else "", key=f"dialog_email_{contatto_id}")
            nuovo_telefono = st.text_input("Telefono", value=info_contatto['Telefono'] if pd.notna(info_contatto['Telefono']) else "", key=f"dialog_telefono_{contatto_id}")
            nuova_provenienza = st.selectbox("Provenienza Lead", OPZIONI_PROVENIENZA, index=OPZIONI_PROVENIENZA.index(info_contatto['Provenienza']) if info_contatto['Provenienza'] in OPZIONI_PROVENIENZA else 0, key=f"dialog_prov_{contatto_id}")
            
            utente_corrente_nome = info_contatto['Assegnato a']
            idx_ut = list(dict_utenti.keys()).index(utente_corrente_nome) if (pd.notna(utente_corrente_nome) and utente_corrente_nome in dict_utenti) else 0
            nuovo_assegnato = st.selectbox("Assegnato a Utente", list(dict_utenti.keys()), index=idx_ut, key=f"dialog_ass_{contatto_id}")
        
        valore_data_ins = (
            pd.to_datetime(info_contatto['Data Inserimento']).date()
            if pd.notna(info_contatto['Data Inserimento'])
            else datetime.today().date()
        )
        nuova_data_inserimento = st.date_input(
            "Data Inserimento",
            value=valore_data_ins,
            min_value=datetime(2000, 1, 1).date(),
            format="DD/MM/YYYY",
            key=f"dialog_data_ins_{contatto_id}"
        )
        
        nuove_note = st.text_area(
            "Note",
            value=info_contatto['Note'] if pd.notna(info_contatto['Note']) else "",
            key=f"dialog_note_{contatto_id}"
        )
        
        if st.form_submit_button("💾 Salva Modifiche Anagrafica", use_container_width=True):
            if not (nuovo_nome.strip() and nuovo_cognome.strip()):
                st.error("⚠️ Nome e Cognome non possono essere vuoti!")
            elif nuova_email.strip() and ("@" not in nuova_email or "." not in nuova_email):
                st.error("⚠️ Inserisci un indirizzo Email valido.")
            elif nuovo_telefono.strip() and not any(char.isdigit() for char in nuovo_telefono):
                st.error("⚠️ Il numero di Telefono non è valido.")
            else:
                esegui_query(
                    "UPDATE contatti SET nome=:n, cognome=:c, azienda=:a, email=:e, telefono=:t, ruolo=:r, provenienza_lead=:p, note=:note, data_inserimento=:data_ins, utente_id=:uid WHERE id=:id",
                    {
                        "n": nuovo_nome.strip(),
                        "c": nuovo_cognome.strip(),
                        "a": nuova_azienda.strip(),
                        "e": nuova_email.strip(),
                        "t": nuovo_telefono.strip(),
                        "r": nuovo_ruolo.strip(),
                        "p": nuova_provenienza,
                        "note": nuove_note.strip(),
                        "data_ins": nuova_data_inserimento,
                        "uid": dict_utenti[nuovo_assegnato],
                        "id": int(contatto_id)
                    }
                )
                st.cache_data.clear()
                st.session_state.chiave_griglia_contatti += 1
                st.success("Contatto aggiornato!")
                st.rerun()

    # STORICO ATTIVITÀ
    st.write("---")
    st.write("### 📋 Storico Attività del Contatto")
    attivita_df = leggi_query("SELECT descrizione as \"Attività\", data_scadenza as \"Scadenza\", stato as \"Stato\" FROM attivita WHERE contatto_id = :cid ORDER BY data_scadenza DESC", {"cid": int(contatto_id)})
    if not attivita_df.empty:
        attivita_df["Scadenza"] = pd.to_datetime(attivita_df["Scadenza"]).dt.strftime('%d/%m/%Y')
        st.dataframe(attivita_df, use_container_width=True, hide_index=True)
    else: 
        st.info("Nessuna attività registrata per questo contatto.")

    # STORICO INCONTRI & STEP COMUNICAZIONE
    st.write("---")
    st.write("### 📆 Storico Incontri & Step")
    incontri_df = leggi_query("""
        SELECT a.data_appuntamento as "Data",
               TO_CHAR(a.ora_inizio, 'HH24:MI') || ' - ' || TO_CHAR(a.ora_fine, 'HH24:MI') as "Orario",
               a.step_comunicazione as "Step",
               a.modalita as "Modalità",
               a.stato as "Stato",
               CASE WHEN a.contratto_firmato THEN '✅ Sì' ELSE 'No' END as "Contratto",
               a.prezzo_contratto as "Prezzo (€)",
               a.commissione as "Comm. 15% (€)",
               u.username as "Utente",
               a.note as "Note"
        FROM appuntamenti a
        LEFT JOIN utenti u ON a.utente_id = u.id
        WHERE a.contatto_id = :cid
        ORDER BY a.data_appuntamento DESC, a.ora_inizio DESC
    """, {"cid": int(contatto_id)})
    if not incontri_df.empty:
        incontri_df["Data"] = pd.to_datetime(incontri_df["Data"]).dt.strftime('%d/%m/%Y')
        st.dataframe(incontri_df, use_container_width=True, hide_index=True)
    else:
        st.info("Nessun appuntamento registrato per questo contatto.")

    # PULSANTE ELIMINA CONTATTO
    st.write("---")
    if st.button("🗑️ Elimina Definitivamente questo Contatto", type="primary", use_container_width=True, key=f"btn_modal_del_contatto_{contatto_id}"):
        esegui_query("DELETE FROM contatti WHERE id = :id", {"id": int(contatto_id)})
        st.cache_data.clear()
        st.session_state.chiave_griglia_contatti += 1
        st.success("Contatto eliminato!")
        st.rerun()

# ==================== SCHERMATA DI LOGIN & PERSISTENZA ====================

# 1. Verifichiamo se esiste un ID sessione negli URL Query Params
if "session_uid" in st.query_params and not st.session_state.logged_in:
    try:
        saved_uid = int(st.query_params["session_uid"])
        with engine.connect() as conn:
            user_df = pd.read_sql_query(
                text("SELECT id, username, puo_vedere_tutti FROM utenti WHERE id = :uid"),
                conn, params={"uid": saved_uid}
            )
            if not user_df.empty:
                st.session_state.logged_in = True
                st.session_state.user_id = int(user_df.iloc[0]['id'])
                st.session_state.username = user_df.iloc[0]['username']
                val_perm = user_df.iloc[0]['puo_vedere_tutti']
                st.session_state.puo_vedere_tutti = bool(val_perm) if pd.notna(val_perm) else False
    except ValueError:
        st.query_params.clear()

# 2. Se l'utente non è loggato, mostra la form di Login
if not st.session_state.logged_in:
    st.title("🔒 Domosense CRM - Accesso")
    
    with st.form("login_form"):
        st.subheader("Inserisci le tue credenziali")
        username_input = st.text_input("Nome utente")
        password_input = st.text_input("Password", type="password")
        submit_login = st.form_submit_button("Accedi")
        
        if submit_login:
            with engine.connect() as conn:
                user_df = pd.read_sql_query(
                    text("SELECT id, username, password, puo_vedere_tutti FROM utenti WHERE username = :user"),
                    conn, params={"user": username_input.strip()}
                )
            
            if not user_df.empty:
                stored_hash = str(user_df.iloc[0]['password'])
                
                if stored_hash.startswith('$2b$') or stored_hash.startswith('$2a$'):
                    try:
                        password_corretta = bcrypt.checkpw(
                            password_input.strip().encode('utf-8'), 
                            stored_hash.encode('utf-8')
                        )
                    except ValueError:
                        password_corretta = False
                else:
                    password_corretta = (password_input.strip() == stored_hash.strip())
                    if password_corretta:
                        nuovo_hash = bcrypt.hashpw(
                            password_input.strip().encode('utf-8'), 
                            bcrypt.gensalt()
                        ).decode('utf-8')
                        esegui_query(
                            "UPDATE utenti SET password = :h WHERE id = :uid",
                            {"h": nuovo_hash, "uid": int(user_df.iloc[0]['id'])}
                        )
                
                if password_corretta:
                    uid = int(user_df.iloc[0]['id'])
                    val_perm = user_df.iloc[0]['puo_vedere_tutti']
                    st.session_state.logged_in = True
                    st.session_state.user_id = uid
                    st.session_state.username = user_df.iloc[0]['username']
                    st.session_state.puo_vedere_tutti = bool(val_perm) if pd.notna(val_perm) else False
                    
                    st.query_params["session_uid"] = str(uid)
                    
                    st.success("Accesso effettuato!")
                    st.rerun()
                else:
                    st.error("Nome utente o Password errati.")
            else:
                st.error("Nome utente o Password errati.")
    st.stop()

# ==================== APPLICATIVO LOGGATO ====================
# --- CONTROLLO AUTOMATICO ATTIVITÀ SCADUTE AL LOGIN ---
if st.session_state.logged_in and not st.session_state.avviso_scadute_mostrato:
    query_check_scadute = """
        SELECT COUNT(*) as tot
        FROM attivita a
        JOIN contatti c ON a.contatto_id = c.id
        WHERE c.utente_id = :uid AND a.data_scadenza < CURRENT_DATE AND a.stato != 'Completata'
    """
    tot_scadute_utente = leggi_query(query_check_scadute, {"uid": st.session_state.user_id}).iloc[0]['tot']
    
    if tot_scadute_utente > 0:
        conferma_scadute_dialog(tot_scadute_utente)

# --- BARRA LATERALE: SOLO AZIONI GLOBALI E UTENTE ---
st.sidebar.image("logo.png", use_container_width=True)

st.sidebar.title("📁 Menu Principale")
st.sidebar.write(f"👤 Utente: **{st.session_state.username}**")

# La spunta multi-utente compare SOLO agli utenti abilitati (puo_vedere_tutti = TRUE)
if st.session_state.puo_vedere_tutti:
    mostra_tutti = st.sidebar.checkbox("👀 Mostra dati di tutti gli utenti", value=False)
else:
    mostra_tutti = False

# --- METRICHE KPI NELLA BARRA LATERALE IN CACHE ---
st.sidebar.write("---")
st.sidebar.subheader("📊 Metriche Rapide")

tot_contatti, tot_da_fare, tot_contratti, tot_commissioni = get_kpi_metrics(st.session_state.user_id, mostra_tutti)

with st.sidebar:
    col_k1, col_k2 = st.columns(2)
    col_k1.metric("👥 Contatti", tot_contatti)
    col_k2.metric("📋 Da Fare", tot_da_fare)
    col_k3, col_k4 = st.columns(2)
    col_k3.metric("🏆 Contratti", tot_contratti)
    col_k4.metric("💶 Comm. 15%", f"€ {tot_commissioni:,.2f}")

st.sidebar.write("---")
if st.sidebar.button("Logout", type="secondary", use_container_width=True):
    st.session_state.logged_in = False
    st.session_state.user_id = None
    st.session_state.username = ""
    st.session_state.puo_vedere_tutti = False
    st.session_state.avviso_scadute_mostrato = False
    st.session_state.vai_a_scadute = False
    
    st.query_params.clear()
    st.cache_data.clear() 
    st.rerun()

# ==================== AREA CENTRALE ULTRA-RAPIDA (TABS AD ALBERO) ====================
col_sinistra, col_logo, col_destra = st.columns([1, 2, 1])
with col_logo:
    st.image("logo.png", use_container_width=True)

st.write("")
st.title("Domosense CRM")

# --- VISTA PRIORITARIA REINDIRIZZAMENTO ATTIVITÀ SCADUTE ---
if st.session_state.get("vai_a_scadute", False):
    st.error("🚨 **GESTIONE ATTIVITÀ SCADUTE IN PRIMO PIANO**")
    
    if st.button("✖️ Chiudi e Torna alla Vista Standard", type="secondary"):
        st.session_state.vai_a_scadute = False
        st.rerun()
        
    st.write("---")
    
    if mostra_tutti:
        query_overdue = """
            SELECT a.id as attivita_id, u.username as "Assegnato a", c.nome || ' ' || c.cognome as "Contatto", c.azienda as "Azienda", 
                   a.descrizione as "Attività", a.data_scadenza as "Data Scadenza", a.stato as "Stato", c.utente_id
            FROM attivita a 
            JOIN contatti c ON a.contatto_id = c.id
            LEFT JOIN utenti u ON c.utente_id = u.id
            WHERE a.data_scadenza < CURRENT_DATE AND a.stato != 'Completata'
            ORDER BY a.data_scadenza ASC
        """
        df_overdue = leggi_query(query_overdue)
    else:
        query_overdue = """
            SELECT a.id as attivita_id, u.username as "Assegnato a", c.nome || ' ' || c.cognome as "Contatto", c.azienda as "Azienda", 
                   a.descrizione as "Attività", a.data_scadenza as "Data Scadenza", a.stato as "Stato", c.utente_id
            FROM attivita a 
            JOIN contatti c ON a.contatto_id = c.id
            LEFT JOIN utenti u ON c.utente_id = u.id
            WHERE c.utente_id = :uid AND a.data_scadenza < CURRENT_DATE AND a.stato != 'Completata'
            ORDER BY a.data_scadenza ASC
        """
        df_overdue = leggi_query(query_overdue, {"uid": st.session_state.user_id})

    if not df_overdue.empty:
        df_vis_overdue = df_overdue.copy().reset_index(drop=True)
        df_vis_overdue["Data Scadenza"] = pd.to_datetime(df_vis_overdue["Data Scadenza"]).dt.strftime('%d/%m/%Y')
        
        st.write("👇 **Clicca su una qualsiasi riga della tabella per aprire la finestra di modifica/eliminazione:**")
        
        scelta_overdue = st.dataframe(
            df_vis_overdue[["Assegnato a", "Contatto", "Azienda", "Attività", "Data Scadenza", "Stato"]],
            use_container_width=True,
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key=f"griglia_overdue_direct_{st.session_state.chiave_griglia_overdue}"
        )
        
        righe_selezionate = scelta_overdue.get("selection", {}).get("rows", [])
        
        if righe_selezionate and righe_selezionate[0] < len(df_vis_overdue):
            riga_att = df_vis_overdue.iloc[righe_selezionate[0]]
            id_att = riga_att["attivita_id"]
            owner_uid = riga_att["utente_id"]
            is_owner = pd.notna(owner_uid) and int(owner_uid) == int(st.session_state.user_id)
            
            with st.spinner("⏳ Apertura attività..."):
                gestione_attivita_scaduta_dialog(id_att, riga_att, is_owner)
    else:
        st.success("🎉 Nessuna attività scaduta! Ottimo lavoro.")
    
    st.write("---")
    st.stop()

sezione_attiva = st.radio(
    "Navigazione Principale",
    ["👥 Sezione Contatti", "📅 Sezione Attività", "📆 Calendario Appuntamenti"],
    horizontal=True,
    label_visibility="collapsed",
    key="nav_macro_sezione"
)
st.write("---")

# ==================== 1. MACRO TAB: CONTATTI ====================
if sezione_attiva == "👥 Sezione Contatti":
    sotto_tab_info, sotto_tab_add_c = st.tabs(["ℹ️ Info e Gestione Contatto", "➕ Aggiungi Contatto"])
    
    # --- SOTTOMENU: INFO E GESTIONE CONTATTO ---
    with sotto_tab_info:
        if mostra_tutti:
            query_contatti = """
                SELECT c.id, c.nome, c.cognome, c.ruolo, c.azienda, c.provenienza_lead, c.email, c.telefono, c.note, c.data_inserimento,
                       EXISTS (
                           SELECT 1 FROM appuntamenti a
                           WHERE a.contatto_id = c.id AND a.contratto_firmato = TRUE
                       ) as contratto_firmato,
                       u.username as assegnato_a
                FROM contatti c
                LEFT JOIN utenti u ON c.utente_id = u.id
                ORDER BY c.cognome ASC
            """
            contatti_df = leggi_query(query_contatti)
        else:
            query_contatti = """
                SELECT c.id, c.nome, c.cognome, c.ruolo, c.azienda, c.provenienza_lead, c.email, c.telefono, c.note, c.data_inserimento,
                       EXISTS (
                           SELECT 1 FROM appuntamenti a
                           WHERE a.contatto_id = c.id AND a.contratto_firmato = TRUE
                       ) as contratto_firmato,
                       u.username as assegnato_a
                FROM contatti c
                LEFT JOIN utenti u ON c.utente_id = u.id
                WHERE c.utente_id = :uid
                ORDER BY c.cognome ASC
            """
            contatti_df = leggi_query(query_contatti, {"uid": st.session_state.user_id})

        if not contatti_df.empty:
            col_ricerca, col_reset, col_export = st.columns([3, 1, 1])
            
            with col_ricerca:
                cerca_termine = st_keyup(
                    "🔍 Cerca contatto (Tempo Reale)", 
                    value="", 
                    debounce=350,
                    key=f"cerca_contatto_live_{st.session_state.chiave_griglia_contatti}"
                ).strip()
            
            with col_reset:
                st.write("")
                st.write("")
                if st.button("🔄 Reset", use_container_width=True, key="btn_reset_contatti"):
                    st.session_state.chiave_griglia_contatti += 1
                    st.rerun()
            
            with col_export:
                st.write("")
                st.write("")
                csv_data = contatti_df.to_csv(index=False).encode('utf-8')
                st.download_button(
                    label="📥 Esporta CSV",
                    data=csv_data,
                    file_name=f"contatti_domosense_{datetime.today().strftime('%Y%m%d')}.csv",
                    mime="text/csv",
                    use_container_width=True
                )
            
            contatti_visualizzazione = contatti_df.copy().reset_index(drop=True)
            contatti_visualizzazione.columns = [
                "ID", "Nome", "Cognome", "Ruolo", "Azienda", "Provenienza",
                "Email", "Telefono", "Note", "Data Inserimento", "Contratto", "Assegnato a"
            ]
            contatti_visualizzazione["Data Inserimento"] = pd.to_datetime(
                contatti_visualizzazione["Data Inserimento"], errors="coerce"
            ).dt.date
            contatti_visualizzazione["Contratto"] = contatti_visualizzazione["Contratto"].apply(
                lambda x: "✅ Firmato" if bool(x) else "—"
            )
            
            if cerca_termine:
                nome_str = contatti_visualizzazione["Nome"].fillna("").astype(str)
                cognome_str = contatti_visualizzazione["Cognome"].fillna("").astype(str)
                azienda_str = contatti_visualizzazione["Azienda"].fillna("").astype(str)
                
                nome_cognome = nome_str + " " + cognome_str
                cognome_nome = cognome_str + " " + nome_str
                
                maschera_ricerca = (
                    nome_cognome.str.contains(cerca_termine, case=False, regex=False) |
                    cognome_nome.str.contains(cerca_termine, case=False, regex=False) |
                    azienda_str.str.contains(cerca_termine, case=False, regex=False)
                )
                contatti_visualizzazione = contatti_visualizzazione[maschera_ricerca].reset_index(drop=True)
            
            contatti_visualizzazione = contatti_visualizzazione.sort_values(by=["Cognome", "Nome"], ascending=True).reset_index(drop=True)

            contatti_visualizzazione = contatti_visualizzazione[
                ["ID", "Assegnato a", "Nome", "Cognome", "Ruolo", "Azienda", "Provenienza", "Email", "Telefono", "Note", "Data Inserimento", "Contratto"]
            ]
            
            st.write("👇 **Clicca su una qualsiasi riga della tabella per aprire la scheda del contatto:**")
            
            scelta_griglia = st.dataframe(
                contatti_visualizzazione,
                use_container_width=True,
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                column_config={
                    "ID": None,
                    "Note": None,
                    "Data Inserimento": st.column_config.DateColumn("Data Inserimento", format="DD/MM/YYYY")
                }, 
                key=f"griglia_contatti_main_{st.session_state.chiave_griglia_contatti}"
            )
            
            righe_selezionate = scelta_griglia.get("selection", {}).get("rows", [])
            
            if righe_selezionate and righe_selezionate[0] < len(contatti_visualizzazione):
                info_contatto = contatti_visualizzazione.iloc[righe_selezionate[0]]
                with st.spinner("⏳ Apertura scheda contatto..."):
                    gestione_contatto_dialog(info_contatto)
        else: 
            st.info("Nessun contatto trovato.")

    # --- SOTTOMENU: AGGIUNGI CONTATTO ---
    with sotto_tab_add_c:
        if st.session_state.messaggio_successo_contatto:
            st.success(st.session_state.messaggio_successo_contatto)
            
        dict_utenti = get_mappa_utenti()
        
        with st.form(f"nuovo_contatto_{st.session_state.contact_form_version}"):
            col1, col2 = st.columns(2)
            with col1:
                nome = st.text_input("Nome *")
                cognome = st.text_input("Cognome *")
                ruolo = st.text_input("Ruolo / Lavoro")
                azienda = st.text_input("Azienda")
            with col2:
                email = st.text_input("Email")
                telefono = st.text_input("Telefono")
                provenienza = st.selectbox("Provenienza Lead", OPZIONI_PROVENIENZA)
                lista_nomi_utenti = list(dict_utenti.keys())
                idx_default = lista_nomi_utenti.index(st.session_state.username) if (st.session_state.username in lista_nomi_utenti) else 0
                assegna_a = st.selectbox("Assegna a Utente", lista_nomi_utenti, index=idx_default)
            
            data_inserimento = st.date_input(
                "Data Contatto / Inserimento",
                value=datetime.today().date(),
                min_value=datetime(2000, 1, 1).date(),
                format="DD/MM/YYYY"
            )
            note = st.text_area("Note")
            
            if st.form_submit_button("Salva in Anagrafica"):
                if not (nome.strip() and cognome.strip()):
                    st.error("⚠️ Nome e Cognome sono campi obbligatori!")
                elif email.strip() and ("@" not in email or "." not in email):
                    st.error("⚠️ Inserisci un indirizzo Email valido (es. nome@dominio.it).")
                elif telefono.strip() and not any(char.isdigit() for char in telefono):
                    st.error("⚠️ Il numero di Telefono inserito non sembra valido.")
                else:
                    esegui_query(
                        "INSERT INTO contatti (nome, cognome, azienda, email, telefono, ruolo, provenienza_lead, note, data_inserimento, utente_id) VALUES (:nome, :cognome, :azienda, :email, :telefono, :ruolo, :prov, :note, :data_ins, :uid)",
                        {
                            "nome": nome.strip(),
                            "cognome": cognome.strip(),
                            "azienda": azienda.strip(),
                            "email": email.strip(),
                            "telefono": telefono.strip(),
                            "ruolo": ruolo.strip(),
                            "prov": provenienza,
                            "note": note.strip(),
                            "data_ins": data_inserimento,
                            "uid": dict_utenti[assegna_a]
                        }
                    )
                    st.cache_data.clear()
                    st.session_state.messaggio_successo_contatto = f"✅ Contatto \"{nome} {cognome}\" aggiunto con successo!"
                    st.session_state.contact_form_version += 1
                    st.rerun()

# ==================== 2. MACRO TAB: ATTIVITÀ ====================
elif sezione_attiva == "📅 Sezione Attività":
    sotto_tab_overdue, sotto_tab_scad, sotto_tab_add_a, sotto_tab_gest_a = st.tabs([
        "🚨 Attività Scadute", 
        "🔍 Riepilogo Scadenze Attività", 
        "➕ Aggiungi Attività", 
        "⚙️ Gestione Attività"
    ])
    
    # --- SOTTOMENU: ATTIVITÀ SCADUTE ---
    with sotto_tab_overdue:
        if mostra_tutti:
            query_overdue = """
                SELECT a.id as attivita_id, u.username as "Assegnato a", c.nome || ' ' || c.cognome as "Contatto", c.azienda as "Azienda", 
                       a.descrizione as "Attività", a.data_scadenza as "Data Scadenza", a.stato as "Stato", c.utente_id
                FROM attivita a 
                JOIN contatti c ON a.contatto_id = c.id
                LEFT JOIN utenti u ON c.utente_id = u.id
                WHERE a.data_scadenza < CURRENT_DATE AND a.stato != 'Completata'
                ORDER BY a.data_scadenza ASC
            """
            df_overdue = leggi_query(query_overdue)
        else:
            query_overdue = """
                SELECT a.id as attivita_id, u.username as "Assegnato a", c.nome || ' ' || c.cognome as "Contatto", c.azienda as "Azienda", 
                       a.descrizione as "Attività", a.data_scadenza as "Data Scadenza", a.stato as "Stato", c.utente_id
                FROM attivita a 
                JOIN contatti c ON a.contatto_id = c.id
                LEFT JOIN utenti u ON c.utente_id = u.id
                WHERE c.utente_id = :uid AND a.data_scadenza < CURRENT_DATE AND a.stato != 'Completata'
                ORDER BY a.data_scadenza ASC
            """
            df_overdue = leggi_query(query_overdue, {"uid": st.session_state.user_id})

        if not df_overdue.empty:
            st.error(f"⚠️ Trovate **{len(df_overdue)}** attività scadute non completate!")
            
            df_vis_overdue = df_overdue.copy().reset_index(drop=True)
            df_vis_overdue["Data Scadenza"] = pd.to_datetime(df_vis_overdue["Data Scadenza"]).dt.strftime('%d/%m/%Y')
            
            st.write("👇 **Clicca su una qualsiasi riga della tabella per aprire la finestra di gestione:**")
            
            scelta_overdue = st.dataframe(
                df_vis_overdue[["Assegnato a", "Contatto", "Azienda", "Attività", "Data Scadenza", "Stato"]],
                use_container_width=True,
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                key=f"griglia_overdue_tab_{st.session_state.chiave_griglia_overdue}"
            )
            
            righe_sel = scelta_overdue.get("selection", {}).get("rows", [])
            
            if righe_sel and righe_sel[0] < len(df_vis_overdue):
                riga_att = df_vis_overdue.iloc[righe_sel[0]]
                id_att = riga_att["attivita_id"]
                owner_uid = riga_att["utente_id"]
                is_owner = pd.notna(owner_uid) and int(owner_uid) == int(st.session_state.user_id)
                
                with st.spinner("⏳ Apertura attività..."):
                    gestione_attivita_scaduta_dialog(id_att, riga_att, is_owner)
        else:
            st.success("🎉 Nessuna attività scaduta! Ottimo lavoro.")
    
    # --- SOTTOMENU: RIEPILOGO SCADENZE ATTIVITÀ ---
    with sotto_tab_scad:
        oggi = datetime.today()
        tra_sette_giorni = oggi + timedelta(days=7)
    
        col1, col2 = st.columns(2)
        with col1: data_inizio = st.date_input("Da data", oggi, format="DD/MM/YYYY")
        with col2: data_fine = st.date_input("A data", tra_sette_giorni, format="DD/MM/YYYY")
        
        data_fine_esclusiva = data_fine + timedelta(days=1)
    
        if mostra_tutti:
            query = """
                SELECT u.username as "Assegnato a", c.nome || ' ' || c.cognome as "Contatto", c.azienda as "Azienda", 
                   a.descrizione as "Attività", a.data_scadenza as "Data Scadenza", a.stato as "Stato", a.contatto_id
                FROM attivita a 
                JOIN contatti c ON a.contatto_id = c.id
                LEFT JOIN utenti u ON c.utente_id = u.id
                WHERE a.data_scadenza >= :inizio AND a.data_scadenza < :fine 
                ORDER BY a.data_scadenza ASC
            """
            df_riepilogo = leggi_query(query, {"inizio": data_inizio.isoformat(), "fine": data_fine_esclusiva.isoformat()})
        else:
            query = """
                SELECT u.username as "Assegnato a", c.nome || ' ' || c.cognome as "Contatto", c.azienda as "Azienda", 
                   a.descrizione as "Attività", a.data_scadenza as "Data Scadenza", a.stato as "Stato", a.contatto_id
                FROM attivita a 
                JOIN contatti c ON a.contatto_id = c.id
                LEFT JOIN utenti u ON c.utente_id = u.id
                WHERE c.utente_id = :uid AND a.data_scadenza >= :inizio AND a.data_scadenza < :fine 
                ORDER BY a.data_scadenza ASC
            """
            df_riepilogo = leggi_query(query, {"uid": st.session_state.user_id, "inizio": data_inizio.isoformat(), "fine": data_fine_esclusiva.isoformat()})
        
        if not df_riepilogo.empty:
            st.write("🔍 **Ricerca rapida scadenze** (digita per filtrare all'istante):")
            
            col_cerca_att, col_reset_att = st.columns([4, 1])
        
            with col_cerca_att:
                cerca_attivita = st_keyup(
                    "🔍 Cerca attività (Contatto, Azienda o Descrizione):", 
                    value="", 
                    key=f"cerca_attivita_input_{st.session_state.chiave_griglia_scadenze}",
                    debounce=350
                ).strip()
            
            with col_reset_att:
                st.write("")
                st.write("")
                if st.button("🔄 Reset Filtri", use_container_width=True, key="btn_reset_scadenze"):
                    st.session_state.chiave_griglia_scadenze += 1
                    st.rerun()
            
            df_visualizzazione = df_riepilogo.copy()
            
            if cerca_attivita:
                cerca_attivita = cerca_attivita.strip()
                maschera_ricerca = (
                    df_visualizzazione["Contatto"].str.contains(cerca_attivita, case=False, na=False, regex=False) |
                    df_visualizzazione["Azienda"].str.contains(cerca_attivita, case=False, na=False, regex=False) |
                    df_visualizzazione["Attività"].str.contains(cerca_attivita, case=False, na=False, regex=False)
                )
                df_visualizzazione = df_visualizzazione[maschera_ricerca]
            
            df_visualizzazione["Data Scadenza"] = pd.to_datetime(df_visualizzazione["Data Scadenza"]).dt.strftime('%d/%m/%Y')
            
            scelta_scadenze = st.dataframe(
                df_visualizzazione,
                use_container_width=True,
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                column_config={"contatto_id": None}, 
                key=f"griglia_scadenze_attivita_{st.session_state.get('chiave_griglia_scadenze', 0)}"
            )
            
            righe_selezionate = scelta_scadenze.get("selection", {}).get("rows", [])
            
            if righe_selezionate and righe_selezionate[0] < len(df_visualizzazione):
                riga_info = df_visualizzazione.iloc[righe_selezionate[0]]
                id_contatto_selezionato = riga_info["contatto_id"]
                nome_contatto_selezionato = riga_info["Contatto"]
                
                st.write("")
                if st.button(f"📊 Mostra Storico Attività di {nome_contatto_selezionato}", type="secondary"):
                    st.write(f"### 📋 Storico Attività Completo: {nome_contatto_selezionato}")
                    
                    query_storico = """
                        SELECT descrizione as "Attività", data_scadenza as "Scadenza", stato as "Stato" 
                        FROM attivita 
                        WHERE contatto_id = :cid 
                        ORDER BY data_scadenza DESC
                    """
                    storico_df = leggi_query(query_storico, {"cid": int(id_contatto_selezionato)})
                    
                    if not storico_df.empty:
                        storico_df["Scadenza"] = pd.to_datetime(storico_df["Scadenza"]).dt.strftime('%d/%m/%Y')
                        st.dataframe(storico_df, use_container_width=True)
                    else:
                        st.info("Nessuna attività in storico per questo contatto.")
                        
            elif righe_selezionate:
                st.session_state.chiave_griglia_scadenze = st.session_state.get('chiave_griglia_scadenze', 0) + 1
                st.rerun()
        else: 
            st.info("Nessuna attività in questo intervallo di date.")

    # --- SOTTOMENU: AGGIUNGI ATTIVITÀ ---
    with sotto_tab_add_a:
        if st.session_state.messaggio_successo_attivita:
            st.success(st.session_state.messaggio_successo_attivita)
        
        if mostra_tutti:
            contatti_df = leggi_query("SELECT id, nome, cognome, azienda FROM contatti ORDER BY cognome ASC, nome ASC")
        else:
            contatti_df = leggi_query("SELECT id, nome, cognome, azienda FROM contatti WHERE utente_id = :uid ORDER BY cognome ASC, nome ASC", {"uid": st.session_state.user_id})
    
        if not contatti_df.empty:
            mappa_contatti = {
                row['id']: f"{row['cognome']} {row['nome']} ({row['azienda'] if pd.notna(row['azienda']) else ''})"
                for _, row in contatti_df.iterrows()
            }
        
            with st.form(f"nuova_attivita_{st.session_state.activity_form_version}"):
                contatto_id_scelto = st.selectbox(
                    "Associa a Contatto", 
                    options=list(mappa_contatti.keys()), 
                    format_func=lambda cid: mappa_contatti[cid]
                )
                descrizione = st.text_area("Descrizione dell'attività *")
                data_scadenza = st.date_input("Data Scadenza", datetime.today(), format="DD/MM/YYYY")
                stato = st.selectbox("Stato", ["Da fare", "In corso", "Completata"])
            
                if st.form_submit_button("Pianifica Attività"):
                    if descrizione.strip():
                        esegui_query(
                            "INSERT INTO attivita (contatto_id, descrizione, data_scadenza, stato) VALUES (:cid, :desc, :scad, :stato)",
                            {"cid": int(contatto_id_scelto), "desc": descrizione, "scad": data_scadenza, "stato": stato}
                        )
                        st.cache_data.clear()
                        st.session_state.messaggio_successo_attivita = "✅ Nuova attività pianificata!"
                        st.session_state.activity_form_version += 1
                        st.rerun()
        else:
            st.warning("Nessun contatto disponibile. Aggiungi prima un contatto per poter pianificare un'attività.")

    # --- SOTTOMENU: GESTIONE ATTIVITÀ ---
    with sotto_tab_gest_a:
        if mostra_tutti:
            query_all_attivita = """
                SELECT a.id as attivita_id, c.cognome || ' ' || c.nome || ' (' || COALESCE(c.azienda, '') || ')' as contatto_info, a.descrizione, a.data_scadenza, a.stato
                FROM attivita a JOIN contatti c ON a.contatto_id = c.id 
                ORDER BY c.cognome ASC, c.nome ASC, a.data_scadenza ASC
            """
            attivita_totali_df = leggi_query(query_all_attivita)
        else:
            query_all_attivita = """
                SELECT a.id as attivita_id, c.cognome || ' ' || c.nome || ' (' || COALESCE(c.azienda, '') || ')' as contatto_info, a.descrizione, a.data_scadenza, a.stato
                FROM attivita a JOIN contatti c ON a.contatto_id = c.id 
                WHERE c.utente_id = :uid 
                ORDER BY c.cognome ASC, c.nome ASC, a.data_scadenza ASC
            """
            attivita_totali_df = leggi_query(query_all_attivita, {"uid": st.session_state.user_id})
    
        if not attivita_totali_df.empty:
            mappa_attivita = {
                row['attivita_id']: f"[{row['stato']}] {row['contatto_info']} - {row['descrizione'][:40]}..."
                for _, row in attivita_totali_df.iterrows()
            }
        
            id_att_selezionata = st.selectbox(
                "Seleziona l'attività:", 
                options=list(mappa_attivita.keys()), 
                format_func=lambda aid: mappa_attivita[aid]
            )
        
            if id_att_selezionata:
                dati_att = attivita_totali_df[attivita_totali_df["attivita_id"] == id_att_selezionata].iloc[0]
            
                with st.form("modifica_attivita_form"):
                    nuova_descrizione = st.text_area("Descrizione *", value=dati_att["descrizione"])
                    nuova_data = st.date_input("Data Scadenza", pd.to_datetime(dati_att["data_scadenza"]).date(), format="DD/MM/YYYY")
                    stati_possibili = ["Da fare", "In corso", "Completata"]
                    nuovo_stato = st.selectbox("Stato", stati_possibili, index=stati_possibili.index(dati_att["stato"]))
                
                    if st.form_submit_button("Salva Modifiche"):
                        if nuova_descrizione.strip():
                            esegui_query(
                                "UPDATE attivita SET descrizione=:desc, data_scadenza=:scad, stato=:stato WHERE id=:id",
                                {"desc": nuova_descrizione, "scad": nuova_data, "stato": nuovo_stato, "id": int(id_att_selezionata)}
                            )
                            st.cache_data.clear()
                            st.success("Attività aggiornata!")
                            st.rerun()
            
                st.write("---")
                if st.button("Elimina definitivamente questa attività", type="primary"):
                    conferma_eliminazione_attivita_dialog(id_att_selezionata, dati_att["descrizione"][:30])
        else: 
            st.info("Nessuna attività trovata.")

# ==================== 3. MACRO TAB: CALENDARIO APPUNTAMENTI ====================
elif sezione_attiva == "📆 Calendario Appuntamenti":
    vista_cal = st.radio(
        "Vista Calendario",
        ["📆 Calendario & Incontri", "➕ Nuovo Appuntamento"],
        horizontal=True,
        label_visibility="collapsed",
        key="nav_sub_calendario"
    )
    
    # --- SOTTOMENU: CALENDARIO STILE GOOGLE CALENDAR ---
    if vista_cal == "📆 Calendario & Incontri":
        if mostra_tutti:
            query_app = """
                SELECT a.id, a.contatto_id, a.utente_id, a.data_appuntamento, a.ora_inizio, a.ora_fine,
                       a.modalita, a.step_comunicazione, a.stato, a.contratto_firmato,
                       COALESCE(a.prezzo_contratto, 0) as prezzo_contratto,
                       COALESCE(a.commissione, 0) as commissione,
                       a.note,
                       c.nome || ' ' || c.cognome as "Contatto", c.azienda as "Azienda",
                       u.username as "Assegnato a"
                FROM appuntamenti a
                JOIN contatti c ON a.contatto_id = c.id
                LEFT JOIN utenti u ON a.utente_id = u.id
                ORDER BY a.data_appuntamento ASC, a.ora_inizio ASC
            """
            df_app = leggi_query(query_app)
            
        else:
            query_app = """
                SELECT a.id, a.contatto_id, a.utente_id, a.data_appuntamento, a.ora_inizio, a.ora_fine,
                       a.modalita, a.step_comunicazione, a.stato, a.contratto_firmato,
                       COALESCE(a.prezzo_contratto, 0) as prezzo_contratto,
                       COALESCE(a.commissione, 0) as commissione,
                       a.note,
                       c.nome || ' ' || c.cognome as "Contatto", c.azienda as "Azienda",
                       u.username as "Assegnato a"
                FROM appuntamenti a
                JOIN contatti c ON a.contatto_id = c.id
                LEFT JOIN utenti u ON a.utente_id = u.id
                WHERE a.utente_id = :uid OR c.utente_id = :uid
                ORDER BY a.data_appuntamento ASC, a.ora_inizio ASC
            """
            df_app = leggi_query(query_app, {"uid": st.session_state.user_id})

        if not df_app.empty:
            df_app["prezzo_contratto"] = pd.to_numeric(df_app["prezzo_contratto"], errors="coerce").fillna(0.0)
            df_app["commissione"] = pd.to_numeric(df_app["commissione"], errors="coerce").fillna(0.0)
        
        # Filtro per singolo utente riservato ai SuperAdmin con "mostra_tutti" attivo
        utente_filtro_cal = "Tutti gli utenti"
        if mostra_tutti:
            opzioni_utenti_cal = ["Tutti gli utenti"] + sorted(list(get_mappa_utenti().keys()))
            utente_filtro_cal = st.selectbox(
                "👤 Filtra Calendario e Contratti per Utente",
                opzioni_utenti_cal,
                key="filtro_utente_calendario"
            )
        
        df_app_utente = df_app.copy()
        if mostra_tutti and utente_filtro_cal != "Tutti gli utenti" and not df_app_utente.empty:
            df_app_utente = df_app_utente[df_app_utente["Assegnato a"] == utente_filtro_cal]
        
        col_f1, col_f2 = st.columns([3, 1])
        with col_f1:
            solo_contratti = st.checkbox("🏆 Mostra solo appuntamenti con Contratto Firmato", value=False)
        with col_f2:
            if not df_app_utente.empty:
                csv_app = df_app_utente.to_csv(index=False).encode('utf-8')
                st.download_button(
                    label="📥 Esporta Appuntamenti (CSV)",
                    data=csv_app,
                    file_name=f"appuntamenti_domosense_{datetime.today().strftime('%Y%m%d')}.csv",
                    mime="text/csv",
                    use_container_width=True
                )
        
        df_app_filtrato = df_app_utente[df_app_utente["contratto_firmato"] == True] if (solo_contratti and not df_app_utente.empty) else df_app_utente
        
        st.caption("🟢 **Verde**: Contratto Firmato | 🔵 **Blu**: Programmato | ⚪ **Grigio**: Svolto | 🔴 **Rosso**: Rimandato / Annullato")
        
        eventi_calendario = []
        if not df_app_filtrato.empty:
            for _, row in df_app_filtrato.iterrows():
                data_str = pd.to_datetime(row["data_appuntamento"]).strftime("%Y-%m-%d")
                ora_ini_str = parse_ora(row["ora_inizio"]).strftime("%H:%M:%S")
                ora_fin_str = parse_ora(row["ora_fine"]).strftime("%H:%M:%S")
                
                if bool(row["contratto_firmato"]):
                    colore = "#28a745"
                    prezzo_ev = float(row["prezzo_contratto"]) if pd.notna(row["prezzo_contratto"]) else 0.0
                    prefisso = f"🏆 (€ {prezzo_ev:,.0f}) " if prezzo_ev > 0 else "🏆 "
                elif row["stato"] == "Programmato":
                    colore = "#1f77b4"
                    prefisso = ""
                elif row["stato"] == "Svolto":
                    colore = "#6c757d"
                    prefisso = ""
                else:
                    colore = "#dc3545"
                    prefisso = ""
                
                titolo = f"{prefisso}{row['Contatto']} ({row['step_comunicazione']})"
                if mostra_tutti and utente_filtro_cal == "Tutti gli utenti" and pd.notna(row["Assegnato a"]):
                    titolo = f"[{row['Assegnato a']}] {titolo}"
                
                eventi_calendario.append({
                    "id": str(row["id"]),
                    "title": titolo,
                    "start": f"{data_str}T{ora_ini_str}",
                    "end": f"{data_str}T{ora_fin_str}",
                    "backgroundColor": colore,
                    "borderColor": colore
                })

        
        calendar_options = {
            "editable": False,
            "selectable": False,
            "locale": "it",
            "firstDay": 1,
            "initialView": "timeGridWeek",
            "height": 650,
            "slotMinTime": "07:00:00",
            "slotMaxTime": "21:00:00",
            "allDaySlot": False,
            "nowIndicator": True,
            "headerToolbar": {
                "left": "prev,next today",
                "center": "title",
                "right": "dayGridMonth,timeGridWeek,timeGridDay,listWeek"
            },
            "buttonText": {
                "today": "Oggi",
                "month": "Mese",
                "week": "Settimana",
                "day": "Giorno",
                "list": "Agenda"
            }
        }
        
        cal_state = calendar(
            events=eventi_calendario,
            options=calendar_options,
            key=f"calendario_appuntamenti_{st.session_state.chiave_calendario}_{mostra_tutti}_{utente_filtro_cal}_{solo_contratti}"
        )
        
        if cal_state and cal_state.get("callback") == "eventClick":
            evento_cliccato = cal_state.get("eventClick", {}).get("event", {})
            event_id = evento_cliccato.get("id")
            if event_id and not df_app.empty:
                app_trovato = df_app[df_app["id"] == int(event_id)]
                if not app_trovato.empty:
                    dati_app = app_trovato.iloc[0]
                    is_owner = pd.notna(dati_app["utente_id"]) and int(dati_app["utente_id"]) == int(st.session_state.user_id)
                    with st.spinner("⏳ Apertura appuntamento..."):
                        gestione_appuntamento_dialog(dati_app, is_owner)
        
        # --- RIEPILOGO CONTRATTI FIRMATI E COMMISSIONI MENSILI ---
        st.write("---")
        st.subheader("💼 Riepilogo Contratti Firmati e Commissioni (15%)")
        
        df_contratti = df_app_utente[df_app_utente["contratto_firmato"] == True].copy() if not df_app_utente.empty else pd.DataFrame()
        mese_corrente = datetime.today().strftime("%Y-%m")
        
        if not df_contratti.empty:
            df_contratti["Mese"] = pd.to_datetime(df_contratti["data_appuntamento"]).dt.strftime("%Y-%m")
            mesi_disponibili = sorted(list(set(df_contratti["Mese"].tolist() + [mese_corrente])), reverse=True) + ["Tutti i mesi"]
        else:
            mesi_disponibili = [mese_corrente, "Tutti i mesi"]
        
        mese_scelto = st.selectbox(
            "📅 Mese di riferimento (pagamenti mensili)",
            mesi_disponibili,
            index=mesi_disponibili.index(mese_corrente),
            key="filtro_mese_contratti"
        )
        
        if not df_contratti.empty:
            df_contratti_mese = df_contratti if mese_scelto == "Tutti i mesi" else df_contratti[df_contratti["Mese"] == mese_scelto]
        else:
            df_contratti_mese = pd.DataFrame()
        
        if not df_contratti_mese.empty:
            tot_contr_mese = len(df_contratti_mese)
            tot_prezzo_mese = float(df_contratti_mese["prezzo_contratto"].sum())
            tot_comm_mese = float(df_contratti_mese["commissione"].sum())
            
            col_m1, col_m2, col_m3 = st.columns(3)
            col_m1.metric("🏆 Contratti Firmati", tot_contr_mese)
            col_m2.metric("💶 Totale Contratti", f"€ {tot_prezzo_mese:,.2f}")
            col_m3.metric("💼 Totale Commissioni (15%)", f"€ {tot_comm_mese:,.2f}")
            
            # Se il SuperAdmin vede "Tutti gli utenti", mostra anche il riepilogo raggruppato per utente
            if mostra_tutti and utente_filtro_cal == "Tutti gli utenti":
                riepilogo_utenti = (
                    df_contratti_mese.groupby("Assegnato a", dropna=False)
                    .agg(
                        Contratti=("id", "count"),
                        Totale_Contratti=("prezzo_contratto", "sum"),
                        Commissioni_15=("commissione", "sum")
                    )
                    .reset_index()
                    .rename(columns={
                        "Assegnato a": "Utente",
                        "Totale_Contratti": "Totale Contratti (€)",
                        "Commissioni_15": "Commissioni 15% (€)"
                    })
                )
                st.write("#### 📊 Totali del periodo per singolo utente")
                st.dataframe(
                    riepilogo_utenti,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Totale Contratti (€)": st.column_config.NumberColumn(format="€ %.2f"),
                        "Commissioni 15% (€)": st.column_config.NumberColumn(format="€ %.2f")
                    }
                )
            
            st.write("#### 📄 Dettaglio singoli contratti firmati")
            df_contratti_vis = df_contratti_mese.copy()
            df_contratti_vis["Data"] = pd.to_datetime(df_contratti_vis["data_appuntamento"]).dt.strftime("%d/%m/%Y")
            df_contratti_vis = df_contratti_vis[["Data", "Assegnato a", "Contatto", "Azienda", "prezzo_contratto", "commissione"]].rename(
                columns={"prezzo_contratto": "Prezzo (€)", "commissione": "Commissione 15% (€)"}
            )
            st.dataframe(
                df_contratti_vis,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Prezzo (€)": st.column_config.NumberColumn(format="€ %.2f"),
                    "Commissione 15% (€)": st.column_config.NumberColumn(format="€ %.2f")
                }
            )
        else:
            st.info(f"Nessun contratto firmato per il periodo selezionato ({mese_scelto}).")
    
    # --- SOTTOMENU: NUOVO APPUNTAMENTO ---
    elif vista_cal == "➕ Nuovo Appuntamento":
        if st.session_state.messaggio_successo_appuntamento:
            st.success(st.session_state.messaggio_successo_appuntamento)
            st.session_state.messaggio_successo_appuntamento = None
        
        if mostra_tutti:
            contatti_app_df = leggi_query("SELECT id, nome, cognome, azienda FROM contatti ORDER BY cognome ASC, nome ASC")
        else:
            contatti_app_df = leggi_query("SELECT id, nome, cognome, azienda FROM contatti WHERE utente_id = :uid ORDER BY cognome ASC, nome ASC", {"uid": st.session_state.user_id})
        
        if not contatti_app_df.empty:
            mappa_contatti_app = {
                row['id']: f"{row['cognome']} {row['nome']} ({row['azienda'] if pd.notna(row['azienda']) else ''})"
                for _, row in contatti_app_df.iterrows()
            }
            
            with st.form(f"nuovo_appuntamento_{st.session_state.appointment_form_version}"):
                contatto_id_app = st.selectbox(
                    "Contatto *",
                    options=list(mappa_contatti_app.keys()),
                    format_func=lambda cid: mappa_contatti_app[cid]
                )
                
                col_a1, col_a2, col_a3 = st.columns(3)
                with col_a1:
                    data_app = st.date_input("Data Appuntamento *", value=datetime.today().date(), format="DD/MM/YYYY")
                with col_a2:
                    ora_ini_app = st.time_input("Ora Inizio *", value=time(9, 0), step=900)
                with col_a3:
                    ora_fin_app = st.time_input("Ora Fine *", value=time(10, 0), step=900)
                
                col_a4, col_a5, col_a6 = st.columns(3)
                with col_a4:
                    modalita_app = st.selectbox("Modalità", OPZIONI_MODALITA)
                with col_a5:
                    step_app = st.selectbox("Step della Comunicazione", OPZIONI_STEP)
                with col_a6:
                    stato_app = st.selectbox("Stato Appuntamento", OPZIONI_STATO_APPUNTAMENTO)
                
                col_c1, col_c2 = st.columns(2)
                with col_c1:
                    contratto_app = st.checkbox("🏆 Contratto Firmato", value=False)
                with col_c2:
                    prezzo_app = st.number_input(
                        "💶 Prezzo pagato dal contatto (€)",
                        min_value=0.0,
                        value=0.0,
                        step=50.0,
                        format="%.2f",
                        help="La commissione del 15% viene calcolata automaticamente al salvataggio se 'Contratto Firmato' è attivo."
                    )
                
                note_app = st.text_area("Note / Resoconto incontro")
                
                if st.form_submit_button("📅 Salva Appuntamento"):
                    if ora_fin_app <= ora_ini_app:
                        st.error("⚠️ L'ora di fine deve essere successiva all'ora di inizio.")
                    elif contratto_app and prezzo_app <= 0:
                        st.error("⚠️ Inserisci il prezzo pagato dal contatto (maggiore di 0 €).")
                    else:
                        prezzo_finale = round(float(prezzo_app), 2) if contratto_app else 0.0
                        comm_finale = round(prezzo_finale * 0.15, 2) if contratto_app else 0.0
                        esegui_query(
                            """
                            INSERT INTO appuntamenti (
                                contatto_id, utente_id, data_appuntamento, ora_inizio, ora_fine,
                                modalita, step_comunicazione, stato, contratto_firmato,
                                prezzo_contratto, commissione, note
                            ) VALUES (:cid, :uid, :d, :oi, :of, :m, :step, :stato, :cf, :prezzo, :comm, :n)
                            """,
                            {
                                "cid": int(contatto_id_app),
                                "uid": int(st.session_state.user_id),
                                "d": data_app,
                                "oi": ora_ini_app,
                                "of": ora_fin_app,
                                "m": modalita_app,
                                "step": step_app,
                                "stato": stato_app,
                                "cf": contratto_app,
                                "prezzo": prezzo_finale,
                                "comm": comm_finale,
                                "n": note_app.strip()
                            }
                        )
                        st.cache_data.clear()
                        st.session_state.messaggio_successo_appuntamento = "✅ Appuntamento salvato nel calendario!"
                        st.session_state.appointment_form_version += 1
                        st.session_state.chiave_calendario += 1
                        st.rerun()
        else:
            st.warning("Nessun contatto disponibile. Aggiungi prima un contatto per poter registrare un appuntamento.")
