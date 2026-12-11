"""Translation catalogue used by the public storefront."""
from django import template
from django.utils.translation import get_language

register = template.Library()

TEXT = {
    "skip_to_content": {"fr": "Aller au contenu", "en": "Skip to content", "es": "Ir al contenido", "ar": "انتقل إلى المحتوى"},
    "nav.home": {"fr": "Accueil", "en": "Home", "es": "Inicio", "ar": "الرئيسية"},
    "nav.shop": {"fr": "Boutique", "en": "Shop", "es": "Tienda", "ar": "المتجر"},
    "nav.about": {"fr": "À propos", "en": "About", "es": "Nosotros", "ar": "من نحن"},
    "nav.faq": {"fr": "FAQ", "en": "FAQ", "es": "Preguntas", "ar": "الأسئلة"},
    "nav.contact": {"fr": "Contact", "en": "Contact", "es": "Contacto", "ar": "اتصل بنا"},
    "cart": {"fr": "Panier", "en": "Cart", "es": "Carrito", "ar": "السلة"},
    "language": {"fr": "Langue", "en": "Language", "es": "Idioma", "ar": "اللغة"},
    "open_menu": {"fr": "Ouvrir le menu", "en": "Open menu", "es": "Abrir el menú", "ar": "فتح القائمة"},
    "close_menu": {"fr": "Fermer le menu", "en": "Close menu", "es": "Cerrar el menú", "ar": "إغلاق القائمة"},
    "hero.eyebrow": {"fr": "Kinoush Store · Mode & beauté", "en": "Kinoush Store · Fashion & Beauty", "es": "Kinoush Store · Moda y belleza", "ar": "كينوش ستور · موضة وجمال"},
    "hero.title": {"fr": "Révélez votre élégance naturelle.", "en": "Reveal your natural elegance.", "es": "Revela tu elegancia natural.", "ar": "أبرزي أناقتك الطبيعية."},
    "hero.body": {"fr": "Des pièces mode, accessoires et essentiels beauté choisis pour sublimer ce qui vous ressemble.", "en": "Fashion pieces, accessories and beauty essentials chosen to celebrate your unique style.", "es": "Prendas, accesorios y esenciales de belleza elegidos para realzar tu estilo.", "ar": "أزياء وإكسسوارات وأساسيّات جمال مختارة لتُبرز أسلوبك الخاص."},
    "hero.cta": {"fr": "Découvrir la boutique", "en": "Discover the shop", "es": "Descubrir la tienda", "ar": "اكتشف المتجر"},
    "hero.story": {"fr": "Notre histoire", "en": "Our story", "es": "Nuestra historia", "ar": "قصتنا"},
    "footer.description": {"fr": "Mode, parfums et accessoires soigneusement sélectionnés pour révéler votre élégance.", "en": "Fashion, fragrances and accessories thoughtfully selected to reveal your elegance.", "es": "Moda, fragancias y accesorios seleccionados para revelar tu elegancia.", "ar": "أزياء وعطور وإكسسوارات مختارة بعناية لتُبرز أناقتك."},
}


@register.simple_tag
def store_text(key):
    language = (get_language() or "fr").split("-", 1)[0].lower()
    translations = TEXT.get(key, {})
    return translations.get(language, translations.get("fr", key))
