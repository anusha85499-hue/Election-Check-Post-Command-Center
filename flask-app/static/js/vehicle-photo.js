/* Vehicle check photo: take one with the camera or pick one from the gallery,
   shrink it in the browser, show a preview, and post the compressed image with
   the form. The server writes the file to disk and stores only its path. */
(function () {
  "use strict";

  var MAX_EDGE = 1280;
  var QUALITY = 0.75;
  var pending = null;

  var form = document.getElementById("vehicleCheckForm");
  if (!form) return;

  var camera = document.getElementById("photoCamera");
  var gallery = document.getElementById("photoGallery");
  var preview = document.getElementById("photoPreview");
  var meta = document.getElementById("photoMeta");
  var clear = document.getElementById("photoClear");
  var hidden = document.getElementById("photoData");
  var widthField = document.getElementById("photoWidth");
  var heightField = document.getElementById("photoHeight");

  function formatBytes(bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return Math.round(bytes / 1024) + " KB";
    return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  }

  function showPreview(photo) {
    preview.innerHTML = '<img src="' + photo.dataUrl + '" alt="Photo of the vehicle">';
    meta.innerHTML = "Photo ready: <strong>" + photo.width + " &times; " + photo.height +
      " pixels, " + formatBytes(photo.bytes) + "</strong>. It is compressed again before it is saved.";
    clear.classList.remove("d-none");
  }

  function resetPreview() {
    pending = null;
    hidden.value = "";
    if (widthField) widthField.value = "";
    if (heightField) heightField.value = "";
    preview.innerHTML = '<div class="photo-placeholder"><i class="bi bi-camera"></i>' +
      "<span>No photo yet. Take one with the camera or pick one from the gallery. " +
      "It is compressed before it is saved.</span></div>";
    meta.textContent = "";
    clear.classList.add("d-none");
  }

  function readFile(file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(reader.result); };
      reader.onerror = function () { reject(new Error("the file could not be read")); };
      reader.readAsDataURL(file);
    });
  }

  function loadImage(dataUrl) {
    return new Promise(function (resolve, reject) {
      var image = new Image();
      image.onload = function () { resolve(image); };
      image.onerror = function () { reject(new Error("this file is not an image the browser can read")); };
      image.src = dataUrl;
    });
  }

  function compress(file) {
    return readFile(file).then(loadImage).then(function (image) {
      var scale = Math.min(1, MAX_EDGE / Math.max(image.width, image.height));
      var width = Math.max(1, Math.round(image.width * scale));
      var height = Math.max(1, Math.round(image.height * scale));
      var canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      var context = canvas.getContext("2d");
      context.fillStyle = "#ffffff";
      context.fillRect(0, 0, width, height);
      context.drawImage(image, 0, 0, width, height);
      var dataUrl = canvas.toDataURL("image/jpeg", QUALITY);
      var bytes = Math.round((dataUrl.length - dataUrl.indexOf(",") - 1) * 3 / 4);
      return { dataUrl: dataUrl, width: width, height: height, bytes: bytes };
    });
  }

  function handle(file) {
    if (!file) return;
    if (!/^image\//.test(file.type)) {
      meta.textContent = "That file is not an image. Take a photo or pick a picture.";
      return;
    }
    meta.textContent = "Compressing the photo...";
    compress(file).then(function (photo) {
      pending = photo;
      hidden.value = photo.dataUrl;
      if (widthField) widthField.value = photo.width;
      if (heightField) heightField.value = photo.height;
      showPreview(photo);
    }).catch(function (error) {
      resetPreview();
      meta.textContent = "That photo could not be used (" + error.message + "). Try another one.";
    });
  }

  document.querySelectorAll("[data-photo]").forEach(function (button) {
    button.addEventListener("click", function () {
      var action = button.getAttribute("data-photo");
      if (action === "camera" && camera) camera.click();
      else if (action === "gallery" && gallery) gallery.click();
      else if (action === "clear") resetPreview();
    });
  });

  [camera, gallery].forEach(function (input) {
    if (!input) return;
    input.addEventListener("change", function () {
      if (input.files && input.files[0]) handle(input.files[0]);
      input.value = "";
    });
  });

  form.addEventListener("submit", function (event) {
    if (hidden.value) return;
    if (pending) { hidden.value = pending.dataUrl; return; }
    /* no photo is allowed: the record is saved without one */
  });
})();
