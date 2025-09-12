import qrcode
from PIL import Image

def make_qr(data, out_path='qrcode.png', size=512, fg='#000000', bg='#ffffff'):
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color=fg, back_color=bg).convert('RGBA')
    img = img.resize((size, size), Image.NEAREST)
    img.save(out_path)
    print(f"\nFinish and stored as : {out_path} ({size}x{size})")

if __name__ == '__main__':
    print("=== QR Code Generator ===\n")
    url = input("Please enter a URL or text: ").strip()
    if not url:
        print("No input provided. Exiting.")
        exit()

    filename = input("Please enter a filename (without .png): ").strip()
    if not filename:
        filename = "qrcode"
    if not filename.lower().endswith(".png"):
        filename += ".png"

    make_qr(url, filename)
