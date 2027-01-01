/* Hauteur reelle de l'ecran visible, clavier ouvert.
 *
 * Sur Samsung Internet et certains Chrome Android, 100dvh ne se reduit pas
 * quand le clavier apparait : la barre de saisie passe sous le clavier.
 * visualViewport donne la vraie zone visible, on la publie en variable CSS.
 */
(function () {
  var racine = document.documentElement;

  function ajuster() {
    var vv = window.visualViewport;
    if (!vv) return;
    racine.style.setProperty("--vh-reelle", vv.height + "px");
    // Clavier ouvert : on colle la vue en haut pour eviter le decalage.
    racine.style.setProperty("--clavier", vv.height < window.innerHeight - 120 ? "1" : "0");
  }

  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", ajuster);
    window.visualViewport.addEventListener("scroll", ajuster);
    ajuster();
  }
  window.addEventListener("orientationchange", function () {
    setTimeout(ajuster, 120);
  });
})();
