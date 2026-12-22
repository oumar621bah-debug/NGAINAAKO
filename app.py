import os
import re
import sqlite3
import uuid
from functools import wraps

from flask import (
    Flask,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = "ngainaako-local-development-key"
app.config["DATABASE"] = "ngainaako.db"
app.config["UPLOAD_FOLDER"] = os.path.join(app.root_path, "uploads")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

EXTENSIONS_MEDIA = {
    "image": {"png", "jpg", "jpeg", "gif", "webp"},
    "video": {"mp4", "webm", "mov"},
}

MOTS_CLES_AGRICOLES = {
    "agriculture", "agricole", "agriculteur", "champ", "ferme", "culture",
    "cultiver", "semis", "semence", "récolte", "recolte", "plantation",
    "plante", "légume", "legume", "fruit", "arbre", "engrais", "fumier",
    "compost", "arroser", "arrosage", "irrigation", "sol", "terre",
    "élevage", "elevage", "animal", "animaux", "bétail", "betail",
    "poule", "poulet", "canard", "chèvre", "chevre", "mouton", "bovin",
    "vache", "lapin", "poisson", "étang", "etang", "pâturage", "paturage",
    "fourrage", "vétérinaire", "veterinaire", "vaccin", "mouton",
}

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def init_db():
    db = get_db()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS utilisateurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            numero TEXT UNIQUE,
            email TEXT DEFAULT '',
            mot_de_passe TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'agriculteur',
            region TEXT DEFAULT '',
            cree_le TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS favoris (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            utilisateur_id INTEGER NOT NULL,
            type_element TEXT NOT NULL,
            cle_element TEXT NOT NULL,
            UNIQUE(utilisateur_id, type_element, cle_element),
            FOREIGN KEY(utilisateur_id) REFERENCES utilisateurs(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS publications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            utilisateur_id INTEGER NOT NULL,
            texte TEXT NOT NULL DEFAULT '',
            fichier TEXT NOT NULL DEFAULT '',
            type_media TEXT NOT NULL DEFAULT '',
            categorie TEXT NOT NULL,
            cree_le TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(utilisateur_id) REFERENCES utilisateurs(id) ON DELETE CASCADE
        );
    """)
    # Migration pour les anciennes bases : ajoute numero si manquant
    colonnes = {ligne["name"] for ligne in db.execute("PRAGMA table_info(utilisateurs)").fetchall()}
    if "numero" not in colonnes:
        db.execute("ALTER TABLE utilisateurs ADD COLUMN numero TEXT")
    if "email" not in colonnes:
        db.execute("ALTER TABLE utilisateurs ADD COLUMN email TEXT DEFAULT ''")
    db.commit()

def normaliser_numero(numero):
    chiffres = re.sub(r"\D", "", numero or "")
    if not 8 <= len(chiffres) <= 15:
        return None
    return chiffres

def contenu_agricole(texte):
    texte_normalise = (texte or "").lower()
    return any(mot in texte_normalise for mot in MOTS_CLES_AGRICOLES)

def extension_autorisee(nom_fichier):
    extension = nom_fichier.rsplit(".", 1)[-1].lower() if "." in nom_fichier else ""
    for type_media, extensions in EXTENSIONS_MEDIA.items():
        if extension in extensions:
            return type_media
    return None

def connexion_requise(fonction):
    @wraps(fonction)
    def wrapper(*args, **kwargs):
        if "utilisateur_id" not in session:
            return redirect(url_for("connexion", next=request.path))
        return fonction(*args, **kwargs)
    return wrapper

@app.before_request
def charger_utilisateur():
    utilisateur_id = session.get("utilisateur_id")
    g.utilisateur = None
    if utilisateur_id:
        g.utilisateur = get_db().execute(
            "SELECT * FROM utilisateurs WHERE id = ?", (utilisateur_id,)
        ).fetchone()

with app.app_context():
    init_db()

# DONNEES AGRICOLES
CULTURES = {
    "tomate": {
        "nom": "🍅 Tomate - 90 jours",
        "etapes": [
            ("Jour 1 à 3 : Préparation", "Nettoyer, clôturer, labourer. Planches de 1m."),
            ("Jour 1 à 21 : Pépinière", "Semer à 1cm. Arroser matin et soir."),
            ("Jour 21 : Repiquage", "50cm entre plants, 70cm entre lignes. Repiquer le soir."),
            ("Jour 22 à 60 : Entretien", "Arroser 1x/jour. Engrais Jour 30 et 45."),
            ("Jour 65 à 90 : Récolte", "Cueillir quand c'est rouge. Tous les 3 jours."),
        ]
    },
    "riz": {
        "nom": "🌾 Riz - 120 jours",
        "etapes": [
            ("Préparation", "Labourer et niveler. Préparer les casiers."),
            ("Pépinière", "Semer en pépinière pendant 21 jours."),
            ("Repiquage", "2 à 3 plants par poquet, distance 20cm."),
            ("Récolte", "À 120 jours quand les grains sont jaunes."),
        ]
    },
    "aubergine": {
        "nom": "🍆 Aubergine - 100 à 120 jours",
        "etapes": [
            ("Préparation", "Préparer des planches bien ameublies et enrichies en fumier."),
            ("Pépinière", "Semer en pépinière et ombrager légèrement les jeunes plants."),
            ("Repiquage", "Espacer les plants de 60 cm en tous sens, puis arroser."),
            ("Entretien", "Butter les pieds, désherber et arroser régulièrement."),
            ("Récolte", "Cueillir les fruits brillants avant qu'ils ne deviennent trop mûrs."),
        ]
    },
    "chou": {
        "nom": "🥬 Chou - 70 à 90 jours",
        "etapes": [
            ("Préparation", "Choisir un sol frais, riche et bien drainé."),
            ("Pépinière", "Semer en pepinière pendant 30 à 35 jours."),
            ("Repiquage", "Espacer les plants de 50 cm sur les lignes."),
            ("Entretien", "Arroser régulièrement et surveiller chenilles et pucerons."),
            ("Récolte", "Couper les pommes fermes à la base."),
        ]
    },
    "oignon": {
        "nom": "🧅 Oignon - 90 à 120 jours",
        "etapes": [
            ("Préparation", "Labourer finement un sol meuble et bien drainé."),
            ("Semis", "Semer en pépinière, puis repiquer les plantules à 10 cm."),
            ("Entretien", "Arroser régulièrement sans mouiller les bulbes en formation."),
            ("Désherbage", "Éliminer les mauvaises herbes sans abîmer les racines."),
            ("Récolte", "Arracher lorsque les feuilles jaunissent et sèchent."),
        ]
    },
    "piment": {
        "nom": "🌶️ Piment - 90 à 120 jours",
        "etapes": [
            ("Préparation", "Préparer des planches fertiles et une bonne protection contre le vent."),
            ("Pépinière", "Semer les graines dans un substrat humide."),
            ("Repiquage", "Espacer les plants de 40 à 50 cm."),
            ("Entretien", "Arroser tôt le matin et lutter contre les insectes."),
            ("Récolte", "Cueillir vert ou rouge selon le marché visé."),
        ]
    },
    "gombo": {
        "nom": "Gombo - 60 à 90 jours",
        "etapes": [
            ("Préparation", "Labourer et préparer des lignes sur sol bien drainé."),
            ("Semis", "Semer à 2 cm de profondeur, à 40 cm entre les plantes."),
            ("Entretien", "Arroser aux périodes sèches et désherber régulièrement."),
            ("Récolte", "Cueillir les capsules jeunes tous les deux ou trois jours."),
        ]
    },
    "carotte": {
        "nom": "🥕 Carotte - 75 à 100 jours",
        "etapes": [
            ("Préparation", "Choisir un sol profond, léger et sans mottes."),
            ("Semis", "Semer clair en lignes espacées de 20 à 30 cm."),
            ("Entretien", "Maintenir le sol humide et éclaircir les jeunes plants."),
            ("Récolte", "Arracher les racines quand elles atteignent la grosseur voulue."),
        ]
    },
    "concombre": {
        "nom": "🥒 Concombre - 60 à 80 jours",
        "etapes": [
            ("Préparation", "Préparer des poquets riches en matière organique."),
            ("Semis", "Semer 2 à 3 graines par poquet."),
            ("Entretien", "Conserver les plants les plus vigoureux et arroser régulièrement."),
            ("Récolte", "Cueillir les fruits jeunes tous les deux jours."),
        ]
    },
    "patate-douce": {
        "nom": "🍠 Patate douce - 90 à 150 jours",
        "etapes": [
            ("Préparation", "Préparer des billons ou des buttes bien drainés."),
            ("Plantation", "Planter boutures ou tronçons avec les feuilles apparentes."),
            ("Entretien", "Désherber puis butter les pieds au besoin."),
            ("Récolte", "Découvrir les tubercules quand les feuilles jaunissent."),
        ]
    },
    "manioc": {
        "nom": "🥔 Manioc - 8 à 12 mois",
        "etapes": [
            ("Préparation", "Labourer et préparer des buttes ou des billons."),
            ("Plantation", "Planter des boutures saines, inclinées ou verticales."),
            ("Entretien", "Désherber régulièrement les premiers mois."),
            ("Récolte", "Arracher les racines selon la variété et les besoins du marché."),
        ]
    },
    "mais": {
        "nom": "🌽 Maïs - 90 à 120 jours",
        "etapes": [
            ("Préparation", "Labourer et appliquer du fumier ou compost."),
            ("Semis", "Semer à 20 cm sur les lignes, avec 75 cm entre les lignes."),
            ("Entretien", "Butter, désherber et apporter l'engrais au bon moment."),
            ("Récolte", "Récolter les épis lorsque les grains sont pleins et secs."),
        ]
    },
    "haricot": {
        "nom": "🫘 Haricot - 60 à 90 jours",
        "etapes": [
            ("Préparation", "Choisir un sol léger, riche et bien drainé."),
            ("Semis", "Semer à 3 cm de profondeur, en lignes espacées."),
            ("Entretien", "Arroser sans mouiller les feuilles et enlever les mauvaises herbes."),
            ("Récolte", "Cueillir les gousses jeunes ou attendre la maturité des graines."),
        ]
    },
    "salade": {
        "nom": "🥗 Salade - 30 à 45 jours",
        "etapes": [
            ("Préparation", "Préparer un sol frais, riche et finement travaillé."),
            ("Pépinière", "Semer clair puis repiquer les plants vigoureux."),
            ("Entretien", "Arroser régulièrement, surtout aux fortes chaleurs."),
            ("Récolte", "Couper les pieds avant qu'ils ne montent en graines."),
        ]
    }
}

ANIMAUX = {
    "poulet": {
        "nom": "🐔 Poulet de chair - 45 jours",
        "etapes": [
            ("Maison", "1m² pour 10 poulets. Température 32°C la 1ère semaine."),
            ("Jour 1", "Eau sucrée + vitamine. Aliment démarrage."),
            ("Nourriture", "Jour 1-14 Démarrage, 15-28 Croissance, 29-45 Finition."),
            ("Vaccins", "Jour 7 Newcastle, Jour 14 Gumboro, Jour 21 Rappel."),
            ("Vente", "Poids 1,8 à 2,2 kg. Ne pas dépasser 45 jours."),
        ]
    },
    "poule-pondeuse": {
        "nom": "🐓 Poule pondeuse - production continue",
        "etapes": [
            ("Bâtiment", "Prévoir 4 à 6 poules par m² avec pondoirs propres et ventilés."),
            ("Alimentation", "Donner une alimentation pondeuse riche en calcium."),
            ("Éclairage", "Maintenir 14 à 16 heures de lumière par jour."),
            ("Santé", "Nettoyer régulièrement et appliquer le calendrier vaccinal."),
            ("Récolte", "Ramasser les œufs chaque jour et les conserver au frais."),
        ]
    },
    "chevre": {
        "nom": "🐐 Chèvre - 150 à 180 jours",
        "etapes": [
            ("Abri", "Construire un enclos sec, ombragé et facile à nettoyer."),
            ("Alimentation", "Distribuer feuilles, fourrage, céréales et eau fraîche."),
            ("Reproduction", "Séparer les chèvres avant la mise bas dans une case calme."),
            ("Santé", "Traiter les parasites et vacciner avec un vétérinaire."),
            ("Production", "Traire régulièrement ou vendre les chevreaux selon l'objectif."),
        ]
    },
    "mouton": {
        "nom": "🐑 Mouton - 5 à 6 mois",
        "etapes": [
            ("Abri", "Prévoir un parc propre, ombragé et protégé de la pluie."),
            ("Alimentation", "Fournir pâturage, foin, sel minéral et eau potable."),
            ("Reproduction", "Suivre les saillies et surveiller la mise bas."),
            ("Santé", "Contrôler les parasites internes et externes régulièrement."),
            ("Vente", "Commercialiser les animaux au poids ou selon les besoins des fêtes."),
        ]
    },
    "bovin": {
        "nom": "🐄 Bovin - élevage sur plusieurs mois",
        "etapes": [
            ("Parc", "Aménager un enclos ombragé avec une mangeoire et un point d'eau."),
            ("Alimentation", "Mélanger pâturage, fourrage, résidus agricoles et complément adapté."),
            ("Reproduction", "Faire suivre les chaleurs et organiser l'insémination ou la saillie."),
            ("Santé", "Vacciner, vermifuger et faire contrôler les animaux régulièrement."),
            ("Production", "Faire produire du lait ou engraisser les animaux pour la vente."),
        ]
    },
    "lapin": {
        "nom": "🐇 Lapin - 90 jours",
        "etapes": [
            ("Cages", "Installer des cages ventilées, propres et à l'abri des prédateurs."),
            ("Alimentation", "Distribuer foin, feuilles, granulés et eau toujours disponible."),
            ("Reproduction", "Séparer le mâle après l'accouplement et surveiller la mise bas."),
            ("Soins", "Nettoyer les cages et traiter rapidement les maladies possibles."),
            ("Vente", "Commercialiser les lapins vers 2 à 3 kg selon la race."),
        ]
    },
    "canard": {
        "nom": "🦆 Canard - 70 à 90 jours",
        "etapes": [
            ("Enclos", "Prévoir un abri sec et une zone sécurisée avec eau peu profonde."),
            ("Alimentation", "Fournir aliment démarrage, croissance puis finition."),
            ("Santé", "Maintenir les abreuvoirs propres et appliquer les vaccins nécessaires."),
            ("Surveillance", "Protéger les jeunes canards des chiens, reptiles et oiseaux."),
            ("Vente", "Commercialiser vers 2 à 3 kg selon la race et le marché."),
        ]
    },
    "poisson": {
        "nom": "🐟 Poisson - élevage en étang",
        "etapes": [
            ("Étang", "Préparer un bassin étanche, sans fuite et avec un niveau d'eau stable."),
            ("Alevins", "Acquérir des jeunes poissons sains auprès d'une écloserie."),
            ("Alimentation", "Distribuer une ration adaptée matin et soir sans suralimenter."),
            ("Surveillance", "Contrôler la qualité de l'eau, la mortalité et la croissance."),
            ("Récolte", "Pêcher les poissons selon la taille commerciale recherchée."),
        ]
    }
}

def rechercher_donnees(question):
    texte = question.lower()
    for cle, data in CULTURES.items():
        if cle in texte or data["nom"].lower() in texte:
            return data
    for cle, data in ANIMAUX.items():
        if cle in texte or data["nom"].lower() in texte:
            return data
    return None

def trouver_reponse(question):
    texte = question.lower().strip()
    if not texte:
        return "Pose-moi une question sur une culture ou un élevage."
    data = rechercher_donnees(texte)
    if data:
        etapes = "\n".join(f"- {titre}: {description}" for titre, description in data["etapes"])
        return f"Voici les étapes pour {data['nom']}:\n{etapes}"
    mots_cles = {
        "eau": "Arrose régulièrement, surtout tôt le matin ou en fin de journée, sans mouiller excessivement le feuillage.",
        "arros": "Arrose régulièrement, surtout tôt le matin ou en fin de journée, sans mouiller excessivement le feuillage.",
        "maladie": "Sépare rapidement les plantes ou animaux malades, améliore l'aération et consulte un agent agricole ou vétérinaire.",
        "maladies": "Sépare rapidement les plantes ou animaux malades, améliore l'aération et consulte un agent agricole ou vétérinaire.",
        "engrais": "Utilise du compost ou un engrais adapté après analyse du sol, sans dépasser les doses recommandées.",
        "sem": "Prépare d'abord une pépinière ou un sol propre, puis surveille l'humidité jusqu'à la levée.",
        "vaccin": "Respecte le calendrier sanitaire auprès d'un vétérinaire et conserve les vaccins dans les conditions indiquées.",
        "vente": "Choisis une période avec une bonne demande, vérifie le poids ou la qualité et compare plusieurs acheteurs.",
    }
    for mot, reponse in mots_cles.items():
        if mot in texte:
            return reponse
    return "Je peux renseigner les cultures, les animaux, les étapes, l'arrosage, les engrais, les vaccins et la vente. Indique-moi par exemple: 'Comment cultiver l'aubergine ?'"

@app.route("/")
def accueil():
    favoris = set()
    if g.utilisateur:
        lignes = get_db().execute(
            "SELECT type_element, cle_element FROM favoris WHERE utilisateur_id = ?",
            (g.utilisateur["id"],),
        ).fetchall()
        favoris = {(ligne["type_element"], ligne["cle_element"]) for ligne in lignes}
    publications = get_db().execute(
        """
        SELECT publications.*, utilisateurs.nom AS auteur_nom
        FROM publications
        JOIN utilisateurs ON utilisateurs.id = publications.utilisateur_id
        ORDER BY publications.cree_le DESC
        LIMIT 10
        """
    ).fetchall()
    return render_template(
        "index.html",
        cultures=CULTURES,
        animaux=ANIMAUX,
        favoris=favoris,
        publications=publications,
    )

@app.route("/api/chat", methods=["POST"])
def chat():
    question = request.get_json(silent=True)
    if not isinstance(question, dict):
        return jsonify({"reponse": "Envoie-moi une question valide au format JSON."}), 400
    message = question.get("message")
    if not isinstance(message, str):
        return jsonify({"reponse": "Envoie-moi une question valide."}), 400
    return jsonify({"reponse": trouver_reponse(message.strip())})

@app.route("/culture/<nom>")
def culture(nom):
    data = CULTURES.get(nom)
    if data is None:
        abort(404)
    return render_template("detail.html", data=data)

@app.route("/animal/<nom>")
def animal(nom):
    data = ANIMAUX.get(nom)
    if data is None:
        abort(404)
    return render_template("detail.html", data=data)

@app.route("/inscription", methods=["GET", "POST"])
def inscription():
    if g.utilisateur:
        return redirect(url_for("accueil"))
    erreur = None
    if request.method == "POST":
        nom = request.form.get("nom", "").strip()
        numero = normaliser_numero(request.form.get("numero", "").strip())
        mot_de_passe = request.form.get("mot_de_passe", "")
        role = request.form.get("role", "agriculteur")
        region = request.form.get("region", "").strip()
        if not nom or numero is None or len(mot_de_passe) < 6:
            erreur = "Renseigne ton nom, un numéro de 8 à 15 chiffres et un mot de passe de 6 caractères minimum."
        elif role not in {"agriculteur", "eleveur", "vendeur", "conseiller"}:
            erreur = "Choisis un profil valide."
        else:
            db = get_db()
            if db.execute("SELECT id FROM utilisateurs WHERE numero = ?", (numero,)).fetchone():
                erreur = "Ce numéro est déjà utilisé."
            else:
                db.execute(
                    "INSERT INTO utilisateurs (nom, numero, email, mot_de_passe, role, region) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (nom, numero, "", generate_password_hash(mot_de_passe), role, region),
                )
                db.commit()
                utilisateur = db.execute(
                    "SELECT id FROM utilisateurs WHERE numero = ?", (numero,)
                ).fetchone()
                session.clear()
                session["utilisateur_id"] = utilisateur["id"]
                return redirect(url_for("profil"))
    return render_template("inscription.html", erreur=erreur)

@app.route("/connexion", methods=["GET", "POST"])
def connexion():
    if g.utilisateur:
        return redirect(url_for("accueil"))
    erreur = None
    if request.method == "POST":
        numero = normaliser_numero(request.form.get("numero", "").strip())
        mot_de_passe = request.form.get("mot_de_passe", "")
        utilisateur = None
        if numero is not None:
            utilisateur = get_db().execute(
                "SELECT * FROM utilisateurs WHERE numero = ?", (numero,)
            ).fetchone()
        if utilisateur is None or not check_password_hash(utilisateur["mot_de_passe"], mot_de_passe):
            erreur = "Numéro ou mot de passe incorrect."
        else:
            session.clear()
            session["utilisateur_id"] = utilisateur["id"]
            destination = request.args.get("next")
            return redirect(destination if destination and destination.startswith("/") else url_for("accueil"))
    return render_template("connexion.html", erreur=erreur)

@app.route("/deconnexion")
def deconnexion():
    session.clear()
    return redirect(url_for("accueil"))

@app.route("/profil", methods=["GET", "POST"])
@connexion_requise
def profil():
    db = get_db()
    erreur = None
    if request.method == "POST":
        nom = request.form.get("nom", "").strip()
        numero = normaliser_numero(request.form.get("numero", "").strip())
        role = request.form.get("role", "agriculteur")
        region = request.form.get("region", "").strip()
        if not nom or numero is None:
            erreur = "Le nom et un numéro de 8 à 15 chiffres sont requis."
        elif db.execute(
            "SELECT id FROM utilisateurs WHERE numero = ? AND id != ?",
            (numero, g.utilisateur["id"]),
        ).fetchone():
            erreur = "Ce numéro est déjà utilisé."
        elif role not in {"agriculteur", "eleveur", "vendeur", "conseiller"}:
            erreur = "Choisis un profil valide."
        else:
            db.execute(
                "UPDATE utilisateurs SET nom = ?, numero = ?, role = ?, region = ? WHERE id = ?",
                (nom, numero, role, region, g.utilisateur["id"]),
            )
            db.commit()
            g.utilisateur = db.execute(
                "SELECT * FROM utilisateurs WHERE id = ?", (g.utilisateur["id"],)
            ).fetchone()
    favoris = db.execute(
        "SELECT type_element, cle_element FROM favoris WHERE utilisateur_id = ?",
        (g.utilisateur["id"],),
    ).fetchall()
    return render_template("profil.html", favoris=favoris, cultures=CULTURES, animaux=ANIMAUX, erreur=erreur)

@app.route("/communaute", methods=["GET", "POST"])
def communaute():
    erreur = None
    if request.method == "POST":
        if "utilisateur_id" not in session:
            return redirect(url_for("connexion", next=request.path))
        texte = request.form.get("texte", "").strip()
        categorie = request.form.get("categorie", "")
        fichier = request.files.get("fichier")
        nom_fichier = ""
        type_media = ""
        a_fichier = fichier is not None and fichier.filename != ""
        if categorie not in {"culture", "elevage", "agriculture"}:
            erreur = "Choisis une catégorie agricole."
        elif not texte and not a_fichier:
            erreur = "Ajoute un texte ou un fichier."
        elif not texte and a_fichier:
            erreur = "Ajoute une description agricole pour ta photo / vidéo (10 caractères minimum)."
        elif texte and len(texte) < 10:
            erreur = "Le texte doit contenir au moins 10 caractères."
        elif texte and not contenu_agricole(texte):
            erreur = "La publication doit concerner uniquement l'agriculture ou l'élevage."
        elif a_fichier:
            nom_securise = secure_filename(fichier.filename)
            type_media = extension_autorisee(nom_securise)
            if type_media is None:
                erreur = "Format non accepté. Utilise une image ou une vidéo."
            else:
                nom_fichier = f"{uuid.uuid4().hex}_{nom_securise}"
                fichier.save(os.path.join(app.config["UPLOAD_FOLDER"], nom_fichier))
        if erreur is None:
            get_db().execute(
                """
                INSERT INTO publications
                    (utilisateur_id, texte, fichier, type_media, categorie)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session["utilisateur_id"], texte, nom_fichier, type_media, categorie),
            )
            get_db().commit()
            return redirect(url_for("communaute"))
    publications = get_db().execute(
        """
        SELECT publications.*, utilisateurs.nom AS auteur_nom
        FROM publications
        JOIN utilisateurs ON utilisateurs.id = publications.utilisateur_id
        ORDER BY publications.cree_le DESC
        """
    ).fetchall()
    return render_template(
        "communaute.html",
        publications=publications,
        erreur=erreur,
    )

@app.route("/media/<path:nom_fichier>")
def media(nom_fichier):
    return send_from_directory(app.config["UPLOAD_FOLDER"], nom_fichier)

@app.route("/favori/<type_element>/<cle_element>", methods=["POST"])
@connexion_requise
def basculer_favori(type_element, cle_element):
    collections = {"culture": CULTURES, "animal": ANIMAUX}
    if type_element not in collections or cle_element not in collections[type_element]:
        abort(404)
    db = get_db()
    favori = db.execute(
        "SELECT id FROM favoris WHERE utilisateur_id = ? AND type_element = ? AND cle_element = ?",
        (g.utilisateur["id"], type_element, cle_element),
    ).fetchone()
    if favori:
        db.execute("DELETE FROM favoris WHERE id = ?", (favori["id"],))
        active = False
    else:
        db.execute(
            "INSERT INTO favoris (utilisateur_id, type_element, cle_element) VALUES (?, ?, ?)",
            (g.utilisateur["id"], type_element, cle_element),
        )
        active = True
    db.commit()
    if request.accept_mimetypes.best == "application/json":
        return jsonify({"actif": active})
    return redirect(request.referrer or url_for("accueil"))

@app.errorhandler(404)
def page_not_found(_error):
    return render_template("detail.html", data={
        "nom": "Page introuvable",
        "etapes": [("Erreur 404", "Cette page n'existe pas.")],
    }), 404

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)