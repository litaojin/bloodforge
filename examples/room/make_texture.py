"""Recreate the demo's authored tile/plan PNG with Pillow."""
from pathlib import Path
from PIL import Image, ImageDraw


def main():
    image = Image.new('RGB', (512, 384), '#425560')
    draw = ImageDraw.Draw(image)
    colors = ('#9cb4b4', '#819b9f', '#abc0bd', '#789092')
    for y in range(6):
        for x in range(8):
            l, t = x * 64, y * 64
            draw.rectangle((l + 2, t + 2, l + 61, t + 61), fill=colors[(2*x + 3*y + (x*y) % 3) % 4])
            draw.line((l+3, t+3, l+60, t+3), fill='#c9d5cf')
    with Path(__file__).with_name('grid.png').open('xb') as stream:
        image.save(stream, 'PNG')


if __name__ == '__main__':
    main()
