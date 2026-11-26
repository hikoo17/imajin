let sweetAlertPromise

function loadSweetAlert() {
  if (!sweetAlertPromise) {
    sweetAlertPromise = Promise.all([
      import('sweetalert2'),
      import('sweetalert2/dist/sweetalert2.min.css'),
    ]).then(([module]) => module.default)
  }
  return sweetAlertPromise
}

export async function showAlert(options) {
  const Swal = await loadSweetAlert()
  const dark = document.documentElement.classList.contains('dark')
  const resolvedOptions = typeof options === 'function' ? options(Swal) : options

  return Swal.fire({
    confirmButtonColor: '#9e2a35',
    cancelButtonColor: dark ? '#8a6068' : '#938084',
    background: dark ? '#431218' : '#ffffff',
    color: dark ? '#fff7f7' : '#341419',
    heightAuto: false,
    ...resolvedOptions,
  })
}

export async function confirmAction({
  title,
  text,
  confirmText = 'Lanjutkan',
  danger = false,
}) {
  const result = await showAlert({
    title,
    text,
    icon: 'warning',
    showCancelButton: true,
    focusCancel: true,
    reverseButtons: true,
    confirmButtonText: confirmText,
    cancelButtonText: 'Batal',
    confirmButtonColor: danger ? '#dc2626' : '#9e2a35',
  })

  return result.isConfirmed
}
