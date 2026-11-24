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
    confirmButtonColor: '#567f38',
    cancelButtonColor: dark ? '#55725e' : '#798675',
    background: dark ? '#1d4436' : '#ffffff',
    color: dark ? '#f2f5ea' : '#17362b',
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
    confirmButtonColor: danger ? '#dc2626' : '#567f38',
  })

  return result.isConfirmed
}
