import argparse
import os
from clear_files import clear_all
from download_frames import download
from extract_tab_pics import extract_tab
from clean_tab import make_pdf, mm_to_px

def main():
    parser = argparse.ArgumentParser(description='YouTube Guitar Tab Parser')
    parser.add_argument('url', help='The YouTube URL to parse.')
    parser.add_argument('output_dir', nargs='?', default='output', help='The directory to save the output files.')
    parser.add_argument('--overlap', type=float, default=None,
                        help='Fraction (0-1) of each line the video repeats from the previous line, '
                             'trimmed from the PDF. Omit to auto-detect, use 0 to disable trimming.')
    parser.add_argument('--title', default=None,
                        help='Song title to print at the top of every page.')
    parser.add_argument('--line-spacing', type=float, default=0.0, metavar='MM',
                        help='Blank space between tab lines, in millimetres (default 0).')
    parser.add_argument('--tab-size', type=float, default=3.0, metavar='MM',
                        help='Gap between tab strings, in millimetres; tab drawn larger is '
                             'scaled down to it (default 3).')
    parser.add_argument('--no-pack', action='store_true',
                        help='Print every captured line as its own row, at full width, '
                             'instead of joining short lines and shrinking empty space.')
    args = parser.parse_args()

    main_directory = args.output_dir
    youtube_url = args.url

    if not os.path.exists(main_directory):
        os.makedirs(main_directory)

    clear_all(main_directory)
    download(main_directory, youtube_url)
    extract_tab(main_directory)
    make_pdf(main_directory, overlap_fraction=args.overlap, title=args.title,
             line_gap=mm_to_px(args.line_spacing),
             tab_size=None if args.no_pack else mm_to_px(args.tab_size))

if __name__ == '__main__':
    main()
