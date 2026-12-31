/* Form of a new resource: the "Update automatically" block.
 *
 * While the block is open the file comes from the private source URL, so
 * the public Link field of CKAN is locked with a placeholder and what was
 * typed there moves to the private field. Closing the block undoes it.
 * Without this script the form still works: the server only looks at the
 * private field.
 */
ckan.module("freshfiles-new-resource", function () {
  return {
    options: { placeholder: "" },

    initialize: function () {
      var block = this.el[0];
      var link = document.getElementById("field-resource-url");
      var source = block.querySelector("[name=freshfiles_source_url]");
      var placeholder = this.options.placeholder;
      if (!link || !source) {
        return;
      }

      function update() {
        if (block.open) {
          if (link.value && link.value !== placeholder && !source.value) {
            source.value = link.value;
          }
          link.value = placeholder;
          link.readOnly = true;
        } else if (link.readOnly) {
          link.value = source.value;
          link.readOnly = false;
          source.value = "";
        }
      }

      block.addEventListener("toggle", update);
      update();
    }
  };
});
