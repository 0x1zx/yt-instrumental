import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()  # must run in the entry script of a frozen app
    from yt_instrumental.__main__ import main

    main()
