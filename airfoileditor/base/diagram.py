#!/usr/bin/env pythonbutton_color
# -*- coding: utf-8 -*-

"""  

All abstract diagram items to build a complete diagram view 

"""

import logging
from time               import monotonic
from typing             import override, Type, Hashable

from PyQt6.QtCore       import QMargins, pyqtSignal, QTimer
from PyQt6.QtWidgets    import QVBoxLayout, QHBoxLayout, QGraphicsGridLayout
from PyQt6.QtWidgets    import QWidget
from PyQt6.QtGui        import QColor

import pyqtgraph as pg                          # import PyQtGraph after PyQt6

from .common_utils      import *
from .panels            import Edit_Panel, Container_Panel, add_section_caption
from .widgets           import Widget
from .artist            import Artist, Legend_With_Header, Text_Button

logger = logging.getLogger(__name__)
# logger.setLevel(logging.DEBUG)



class Diagram (QWidget):
    """ 
    Abstract container panel/widget which may hold
     - serveral PlotItems 
     - each having optional view panel sections (to the left) 

    see: https://pyqtgraph.readthedocs.io/en/latest/getting_started/plotting.html

    """

    _width  = (200, None)                           # (min,max) 
    _height = (100, None)                           # (min,max)

    name   = "My Diagram"                           # will be shown in Tabs and used for settings


    def __init__(self, 
                 parent: QWidget,                   # parent widget needed for visibility handling
                 dataObject,                        # function or object to get data object for diagram items
                 width=None, 
                 height=None, 
                 **kwargs):
        super().__init__(parent=parent, **kwargs)

        self._dataObject = dataObject
        self._section_panel = None 
        self._diagram_items_grid_dict = {}

        # set width and height 

        if width is not None: 
            self._width = width
        if height is not None: 
            self._height = height

        Widget._set_width  (self, self._width)
        Widget._set_height (self, self._height)

        # create graphics widget 

        self._graph_widget = pg.GraphicsLayoutWidget (parent=self, show=True, size=None, title=None)
        self.graph_layout.setContentsMargins (20,20,20,10)  # default margins

        # remove default context menu of scene

        self._graph_widget.ci.scene().contextMenu = []

        # create all plot diagram items and setup layout with them  

        self.create_diagram_items () 

        #  add a message view box at bottom   

        self._message_vb = None
        self._add_message_box ()
    
        # create optional view panel add the left side 

        self._viewPanel   = None
        self.create_view_panel ()

        # build main layout with view panel to the left and graphics layout to the right

        l_main = QHBoxLayout()
        l_main.setContentsMargins (QMargins(0, 0, 0, 0))
        l_main.setSpacing (3)

        if self._viewPanel is not None: 
            l_main.addWidget (self._viewPanel)
        l_main.addWidget (self._graph_widget, stretch=10)

        self.setLayout (l_main)


    def __repr__(self) -> str:
        # overwritten to get a nice print string 
        text = '' 
        return f"<{type(self).__name__}{text}>"


    def _settings (self) -> dict:
        """ return dictionary of self settings"""
        d = {}
        return d


    def _set_settings (self, aDict : dict) :
        """ apply settings from a dictionary"""
        # to be overriden
        pass


    def dataObject (self): 
        # to be overloaded - or implemented with semantic name   

        if callable(self._dataObject):
            obj = self._dataObject()
        else: 
            obj = self._dataObject     
        return obj 


    def _add_item (self, anItem: 'Diagram_Item', row, col, rowspan=1, colspan=1, rowStretch=0, columnStretch=0):
        """ adds a diagram item to self list of diagram items  """

        # save all grid paramters of diagram item to be able to rebuild grid 

        args = {**locals()}                                         # make a copy of argumnets 
        args.pop ("self")
        args.pop ("anItem")
        self._diagram_items_grid_dict [anItem] = args               # build dict of diagram items 

        # now add to pg.GraphicsLayout (a proxy of QGraphicsGridLayout)

        graphicsLayout : pg.GraphicsLayout = self._graph_widget.ci

        graphicsLayout.addItem (anItem, row, col, rowspan=rowspan, colspan=colspan)

        if anItem.show: 

            # core of Qt bug hack: set stretch only to visible items 
            if rowStretch:      self.graph_layout.setRowStretchFactor    (row, rowStretch)
            if columnStretch:   self.graph_layout.setColumnStretchFactor (col, columnStretch)

        # connect to visible signal of item to rebuild grid 
        try:
            anItem.sig_visible.disconnect (self._on_item_visible)
        except:
            pass

        if isinstance (anItem, Diagram_Item):
            anItem.sig_visible.connect (self._on_item_visible)


    def _add_message_box (self):
        """ add a message view box in the middle of the grid layout"""

        graphicsLayout : pg.GraphicsLayout = self._graph_widget.ci
        gridLayout : QGraphicsGridLayout   = graphicsLayout.layout

        self._message_vb = pg.ViewBox()
        self._message_vb.hide()
        nrows = gridLayout.rowCount()
        ncols = gridLayout.columnCount()
        if ncols == 0: ncols = 1

        graphicsLayout.addItem (self._message_vb, nrows, 0, rowspan=1, colspan=ncols)


    def _rebuild_grid_layout (self):
        """ rebuild graphics grid layout out of saved diagram items"""

        # ! rebuild is needed because of a Qt bug in QGraphicsGridLayout
        # !     If a stretchFactor is set to a row (column), then this row
        # !     does not disappear completly if the item is hidden
        # !     Therefore a new grid has to be build up with now stretch factor for the hidden item (row)

        # clear current graphicsLayout / delete QGraphicsGridLayout to remove exisating row or column stretches 

        graphicsLayout : pg.GraphicsLayout = self._graph_widget.ci
        graphicsLayout.clear()
        graphicsLayout.rows = {}
        graphicsLayout.layout=QGraphicsGridLayout()                         # hack to set fresh QGridLayout with *no* stretches
        graphicsLayout.setLayout(graphicsLayout.layout)

        # build grid layout with collected diagram items and their row, col specification

        diagram_item: Diagram_Item
        for diagram_item, args in self._diagram_items_grid_dict.items():

            self._add_item (diagram_item, **args)

        self._add_message_box()                                                # add a message box at the bottom                                

        # ensure grid fills the widget - sometimes this little kick is needed 

        self._graph_widget.resizeEvent(None)


    def _get_items (self, item_classes : Type['Diagram_Item'] | list[type['Diagram_Item']]) -> list['Diagram_Item']:
        """get Diagram Items of self having class name(s)

        Args:
            items: class or list of class of Diagram Items to retrieve
        Returns:
            List of Item with this classes
        """
        look_for = [item_classes] if not isinstance (item_classes,list) else item_classes
        result = []
        for item in self.diagram_items:
            if item.__class__ in look_for:
                result.append(item)
        return result 


    def _get_first_item (self, item_class : Type['Diagram_Item']) -> 'Diagram_Item':
        """get first Diagram Items of self having class name(s)"""
        items = self._get_items (item_class)
        if items:
            return items [0]
        else: 
            return None

    def _show_item (self, item_class : Type['Diagram_Item']) -> bool:
        """is first item of item_class shown """
        items = self._get_items (item_class)
        return items[0].show if items else False

    def _set_show_item (self, item_class : Type['Diagram_Item'], 
                                show : bool|None = True, silent=False) :
        """show item(s) of item_class """
        if not isinstance (show, bool):
            return                                          # no action
        for item in self._get_items (item_class):
            item.set_show (show, silent=silent)


    def _get_artist (self, artists : Type[Artist] | list[type[Artist]]) -> list[Artist]:
        """get artists of all my items having class name(s)

        Args:
            artists: class or list of class of Artists to retrieve
        Returns:
            List of artists with this classes
        """
        result = []
        for item in self.diagram_items: 
            result.extend (item._get_artist (artists))
        return result 


    def _show_artist (self, artist_class : Type[Artist], show = True, refresh = True):
        """show on/off of artist having artist_class name """

        for item in self.diagram_items:
            item._show_artist (artist_class, show, refresh=refresh)

    
    @property
    def diagram_items (self) -> list['Diagram_Item']:
        """ list of my diagram items """

        return list (self._diagram_items_grid_dict.keys())


    @property
    def graph_layout (self) -> QGraphicsGridLayout:
        """ the graphics grid layout of self"""
        return self._graph_widget.ci.layout

    @property
    def section_panel (self) -> Edit_Panel | None:
        """ small section panel representing self in view panel"""
        # overload for constructor 
        return self._section_panel
    

    def refresh(self, also_viewRange=True): 
        """ 
        refresh all childs (Diagram_Items) of self
        Args:
           also_viewRange: also re-init viewRange     
        """

        if also_viewRange:                              # also setup view range if not visible
            for item in self.diagram_items:
                item._viewRange_set = False

        if self.isVisible():

            logger.debug (f"{str(self)} refresh - also_viewRange: {also_viewRange}")

            if self._viewPanel:
                self._viewPanel.refresh()               # first view panel as diagram settings could change

            item : Diagram_Item
            for item in self.diagram_items:
                item.refresh()


    @override
    def showEvent (self, ev):
        """ QShowEvent - self becomes visible  - Tab switch or first time"""

        # refresh plotItems - if it is first time they are intially plotted

        item : Diagram_Item
        for item in self.diagram_items:
            if item.show: 
                item.refresh() 

        # refresh all panels on viewPanel 

        if self._viewPanel:
            self._viewPanel.refresh()

        super().showEvent (ev) 



    def create_diagram_items ():
        """ create all plot Items and add them to the layout """
        # to be overlaoded 
        # like ... 
        #   item = Airfoil_Diagram_Item (self, getter=self.airfoil)
        #   self._add_item (item, 0, 0)
        pass


    def create_view_panel (self):
        """ 
        creates a view panel to the left of at least one diagram item 
        has a section_panel
        """

        # build side view panel with the section panels 

        l = QVBoxLayout()

        add_section_caption (l, "Diagrams")

        l.setContentsMargins (QMargins(0, 0, 0, 0)) 
        for item in self.diagram_items:
            if item.section_panel is not None: 
                l.addWidget (item.section_panel,stretch=0)

        # add section panel of self (master) 

        if self.section_panel is not None: l.addWidget (self.section_panel,stretch=0)
        
        l.addStretch (1)

        self._viewPanel = Container_Panel(layout=l, title=self.name, width=250)


    def _on_item_visible (self, aBool, anItem : 'Diagram_Item'):
        """ slot to handle actions when switch on/off of diagram items"""

        nItems = len([item for item in self.diagram_items if item.isVisible()])

        # handle no items visible and first item visible again
        if nItems == 0: 
            self._message_show ("No diagram items selected ")
        else:
            if aBool: 
                self._message_clear()

            # QT Bug: the GraphicsGirdLayout doesn't handle invisible items having stretch properly
            self._rebuild_grid_layout()

        # handle broken XLink if item is made invisible
        if not aBool and nItems > 0:
            for item in self.diagram_items:
                linked_vb : pg.ViewBox = item.viewBox.linkedView(0)
                if item.isVisible() and linked_vb:
                    if not linked_vb.isVisible():
                        item._handle_broken_xLink()

        # handle broken XLink if item is made visible
        if aBool and nItems > 1:
            for item in self.diagram_items:
                if item.xLink_auto and not item.xLinked and item._desired_xLink_name == anItem.name:
                    item.set_xLinked (True)


    def _message_show (self, aMessage):
        """ shows aMessage in the middle of the diagram """
        text = pg.TextItem(aMessage, anchor=(0.5,0))
        text.setPos(0, 0)
        self._message_vb.addItem (text)
        self._message_vb.show()


    def _message_clear (self):
        """ shows aMessage in the middle of the diagram """
        self._message_vb.clear()
        self._message_vb.hide()


    def settings (self) -> dict:
        """ return dictionary of self settings and all child diagram items"""

        s = self._settings()

        # collect diagram items settings
        s_items = {}
        for item in self.diagram_items:
            s_item = item._settings()
            if s_item:                               # avoid empty dicts
                s_items[item.name] = s_item
        if s_items:
            s['items'] = s_items
        
        return s


    def set_settings (self, settings : dict, refresh=True):
        """ 
        Set self settings and all child diagram items from dictionary 
        Args:
            settings: dictionary with settings - may also be parent with self.name as key
        """

        if not isinstance (settings, dict): return
        
        try:
            s = settings[self.name]             # get section of self
        except:
            s = settings                        # use complete dict

        self._set_settings (s)

        # set diagram items settings 
        d_items : dict = s.get ('items', {})
        for item in self.diagram_items:
            item._set_settings (d_items.get(item.name, {}))

        # rebuild the grid layout after applying show on/off
        self._rebuild_grid_layout()

        # ensure at least view panel is refreshed
        if self._viewPanel and refresh:
            self._viewPanel.refresh()

# -----------------------------------------------------------------------------------


class ViewBox_Fixed (pg.ViewBox):
    """
    pyqtgraph ViewBox with fixes for sudden jumps of the view range while zooming and panning:

    - the view transform (pixel -> data) is updated lazily on the next paint. A wheel or drag 
      event arriving before that paint would use the outdated transform of the previous zoom step.
      Therefore the transform is brought up to date before handling these events.
    - allows skipping the first drag event after a context menu interaction, when the user 
      pans the view immediately after.
    """
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._skip_next_drag_start = False


    @override
    def wheelEvent(self, ev, axis=None):
        """ ensure up-to-date view transform before zooming """

        self.updateMatrix()
        super().wheelEvent(ev, axis)

    
    @override
    def mouseDragEvent(self, ev, axis=None):
        """ ensure up-to-date view transform before panning, skip first drag start after menu closes """

        if self.state['mouseMode'] == pg.ViewBox.PanMode:
            if self._skip_next_drag_start and ev.isStart():
                ev.accept()
                self._skip_next_drag_start = False
                return

        self.updateMatrix()
        super().mouseDragEvent(ev, axis)


    def set_skip_next_drag(self, skip: bool):
        """ Set whether to skip the next drag start event """
        self._skip_next_drag_start = skip



class Diagram_Item (pg.PlotItem):
    """ 
    Abstract PlotItem  

    see: https://pyqtgraph.readthedocs.io/en/latest/getting_started/plotting.html

    """

    name        = "Abstract Diagram_Item"               # used for link and section header
    title       = "name"                                # ... will use name as title if None    
    subtitle    = None                                  # optional subtitle 
    legend : Legend_With_Header | None                  # PlotItem's shared, header-capable legend

    min_width   = 300                                   # min size needed - see below 
    min_height  = 150 

    show_buttons = True                                 # show reset buttons
    show_coords  = True                                 # show mouse coordinates
    help_message_min_show_time = 2.0                    # seconds before repeated signal may hide message

    # kinds (classes) of message sources whose help message was shown at least once - 
    #   class wide, so a message is shown only once even if there are several items (e.g. two polar diagrams)
    _help_messages_shown : set = set()

    # Signals 

    sig_visible = pyqtSignal(bool, object)              # when self is set to show/hide 


    def __init__(self, 
                 parent = None,
                 dataObject = None, 
                 show = True,                           # show initially 
                 **kwargs):

        if kwargs.get ('viewBox') is None:
            kwargs['viewBox'] = ViewBox_Fixed (enableMenu=False)

        super().__init__(name=self.name,                # to link view boxes 
                         **kwargs)

        self._dataObject = dataObject
        self._show   = show 
        self._parent : Diagram | None = parent          # parent diagram

        self._section_panel = None                      # view section to the left 
        self._artists : list [Artist] = []              # list of my artists

        self._title_item = None                         # LabelItem of the diagram title
        self._subtitle_item = None  

        self._desired_xLink_name = None                 # name of item to xlink to - if None no xlink
        self._xLink_auto = True                         # if desired xlink name is set - do it automatically

        self._help_messages         = {}                # current help messages which are shown
        self._help_messages_since   = {}                # timestamp when help message became visible
        self._help_messages_anchor  = {}                # optional individual anchor of a help message
        self._help_message_items    = {}

        # Replace PlotItem auto icon button with our own Text_Button

        self._reset_btn = None
        self._auto_btn  = None
        self._vb_state_changed = False
        self._coords_item = None

        self.hideButtons ()                                 # hide pyqtgraph default buttons
        if self.show_buttons:
            self._setup_buttons ()                              # setup our own buttons
        if self.show_coords:
            self._setup_coords_item ()                          # setup coordinate label item

        # set margins (inset) of self - ensure some space for coordinates

        self.setContentsMargins ( 0,20,10,20)

        # PlotItem needs a some size so that inital boundingBox calculation having pixel calculation work properly
        #   - see pixelVectors  (important for clickable and movable (mousesize))
        
        self.setMinimumSize (self.min_width, self.min_height)

        # setup artists - must be override

        self.setup_artists ()

        for artist in self._artists:
            artist.sig_help_message.connect (self._on_help_message)

        # setup view range (must be override) is done in refresh() - 

        self._viewRange_set = False

        # setup axis - can be override
        
        self.setup_axis()

        # no pyqtgraph context menu  - no view box context menu , no plot item 

        self.setMenuEnabled(enableMenu=False, enableViewBoxMenu=False)

        # initial show or hide - use super() - avoid refresh
 
        self.setVisible (show) 


    @override
    def __repr__(self) -> str:
        text = '' 
        return f"<{type(self).__name__}{text}>"


    @override
    def addLegend (self, offset=(30, 30), **kwargs) -> Legend_With_Header:
        """ add or return the shared header-capable legend"""

        return Legend_With_Header.for_plot_item (self, offset=offset, **kwargs)


    def _settings (self) -> dict:
        """ return dictionary of self settings"""
        # default - show state of the item 
        d = {}
        toDict (d, "show", self.show)
        return d


    def _set_settings (self, aDict : dict) :
        """ apply settings from a dictionary"""

        # default - show state of the item 
        show = fromDict(aDict,"show", None)
        if show is not None:
            self.set_show(show)


    def _add_artist (self, artist : Artist):
        """ add a new artist to my list"""  
    
        self._artists.append (artist)
     
    def _get_artist (self, artists : Type[Artist] | list[type[Artist]]) -> list[Artist]:
        """get my artists having class name(s)

        Args:
            artists: class or list of class of Artists to retrieve
        Returns:
            List of artists with this classes
        """
        look_for = [artists] if not isinstance (artists,list) else artists
        result = []
        for artist in self._artists:
            if artist.__class__ in look_for:
                result.append(artist)
        return result 


    def _show_artist (self, artist_class : Type[Artist], show : bool = True, refresh=True):
        """show on/off of artist having artist_class name """

        # logger.debug (f"{self} show artists: {show} - is visible: {self.isVisible()}")
        for artist in self._get_artist (artist_class):
            artist.set_show (show, refresh=refresh)            


    def _on_help_message (self, aArtist : Hashable | None, aMessage: str | None, anchor : dict | None = None):
        """Handle help-message signal updates and refresh help labels.

        The source of a message is normally an Artist - but could be any hashable like self 
        (e.g. for a message about a button of the item which is not an artist).

        Behavior is intentionally strict:
        - First non-empty message from a source is shown.
        - Next non-empty message from the same source hides the message.
        - Once a source has shown a message, later non-empty signals do not re-show
          it unless history is explicitly reset.
        - Explicit dismissal removes messages of the source's class from all items
          in the parent diagram, without resetting history.

        Args:
            anchor: optional position of the message instead of the default stack position 
                    like {'parentPos': (0,0), 'itemPos': (0,0), 'offset': (60,35)}
        """

        if aArtist is not None and not aMessage:
            items = [self]
            if self._parent is not None:
                items.extend (item for item in self._parent.diagram_items if item is not self)
            for item in items:
                sources = [source for source in item._help_messages if type(source) is type(aArtist)]
                for source in sources:
                    item._drop_help_message (source)
                if sources:
                    item._render_help_messages ()
            return

        self._update_help_message_state (aArtist, aMessage, anchor)
        self._render_help_messages ()


    def help_message_was_shown (self, aSource : Hashable) -> bool:
        """ was a help message of this kind of source (its class) already shown - by any item """
        return type(aSource) in Diagram_Item._help_messages_shown


    def _drop_help_message (self, aArtist):
        """Remove the message of a source from the internal state."""

        self._help_messages.pop (aArtist, None)
        self._help_messages_since.pop (aArtist, None)
        self._help_messages_anchor.pop (aArtist, None)


    def _update_help_message_state (self, aArtist : Hashable | None, aMessage: str | None, anchor : dict | None = None):
        """Apply one help-message signal to the internal message state."""

        # Could be called without artist -> refresh only.
        if aArtist is None:
            return

        if not aMessage:
            self._drop_help_message (aArtist)
            return

        if self.help_message_was_shown (aArtist):
            t0 = self._help_messages_since.get (aArtist, 0.0)
            if aArtist in self._help_messages and monotonic() - t0 < self.help_message_min_show_time:
                return
            self._drop_help_message (aArtist)
            return

        self._help_messages[aArtist] = aMessage
        self._help_messages_since[aArtist] = monotonic()
        Diagram_Item._help_messages_shown.add (type(aArtist))
        if anchor:
            self._help_messages_anchor[aArtist] = anchor


    def _clear_help_message_items (self):
        """Remove all rendered help-message label items from the scene."""

        for item in self._help_message_items.values():
            self.scene().removeItem (item)                             # was added directly to the scene via setParentItem
        self._help_message_items = {}


    def _render_help_messages (self):
        """Render current active help messages."""

        self._clear_help_message_items ()

        i = 0
        for artist, message in self._help_messages.items():

            anchor : dict = self._help_messages_anchor.get (artist)
            if anchor:
                parentPos = anchor.get ('parentPos', (0.0,0.0))
                itemPos   = anchor.get ('itemPos',   (0.0,0.0))
                offset    = anchor.get ('offset',    (0,0))
            else:
                parentPos = (0.4,0.03)                                  # parent x starts at PlotItem (including axis)
                itemPos   = (0.0,0.0)
                offset    = (0, i * 20)                                 # stack messages without own anchor
                i += 1

            p1 = pg.LabelItem(f"{message}", color=Artist.COLOR_HELP, size=f"{Artist.SIZE_SMALL}pt")

            p1.setParentItem(self)                                      # add to self (Diagram Item) for absolute position
            p1.anchor(itemPos=itemPos, parentPos=parentPos, offset=offset)
            p1.setZValue(5)

            self._help_message_items[artist] = p1


    def _remove_help_messages (self, reset_history: bool = True):
        """Remove currently shown help messages.

        Args:
            reset_history: If True, also reset the "shown once" history.
        """

        self._clear_help_message_items ()
        self._help_messages = {}
        self._help_messages_since = {}
        self._help_messages_anchor = {}

        if reset_history:
            Diagram_Item._help_messages_shown.clear ()


    def set_desired_xLink_name (self, aName : str | None):
        """ set the name of the item to xlink to """
        self._desired_xLink_name = aName

    @property
    def xLink_auto (self) -> bool:
        """ if desired xlink name is set - do it automatically"""
        return self._xLink_auto and self._desired_xLink_name is not None

    @property
    def xLinked (self) -> bool:
        """ is x axes linked with View Airfoil"""
        linked_vb : pg.ViewBox = self.viewBox.linkedView(0)    
        return linked_vb is not None and linked_vb.isVisible()


    def set_xLinked (self, aBool):
        """ link x axes to View Airfoil"""
        if aBool and self._desired_xLink_name is not None:
            self.viewBox.setXLink(self._desired_xLink_name)
            logger.debug (f"{self} set xLink to {self._desired_xLink_name}" )

        else: 
            self.viewBox.setXLink(None)

    @property
    def show (self) -> bool:
        """ is self shown """

        return self.isVisible ()                        # use Qt visible property 


    def set_show (self, aBool : bool, silent=False):
        """ 
        switch on/off of self
            - will set Qt visibility (independant of parent)
            - will refresh if self is now visible
        """
         
        if not isinstance (aBool, bool):  return 
        
        changed = aBool != self.isVisible ()

        if changed:

            self.setVisible (aBool)                     # Qt visible

        if aBool: 
            if self.isVisible_effective ():             # really visible - really refresh
                self.plot_title ()
                self.refresh_artists ()
                self.setup_viewRange()   
                self._viewRange_set = True
            else:                
                self._viewRange_set = False             # just mark view range dirty

        if changed and self._section_panel is not None: 
            self.section_panel.refresh()

        if changed and not silent:
            self.sig_visible.emit (aBool, self)


    @override
    def close (self):
        # PlotItem override to remove button
        if self._reset_btn is not None:
            self._reset_btn.setParent (None) 
            self._reset_btn = None
        if self._auto_btn is not None:
            self._auto_btn.setParent (None) 
            self._reset_btn = None
        super().close()


    @override
    def hoverEvent(self, ev):
        """ overridden to show coordinates of mouse cursor"""
        super().hoverEvent (ev)

        if self.mouseHovering and self._coords_item is not None:
            pos : pg.Point = self.viewBox.mapSceneToView(ev.scenePos())

            if self.viewBox.viewRect().contains(pos):
                self._coords_item.show()
                self._coords_item.setText (self._coord_as_text (pos))
            else:
                self._coords_item.hide()


    def _coord_as_text (self, pos : pg.Point) -> str:
        """ current mouse coordinates as formatted text string """

        viewRange = self.viewBox.viewRange()
        x_range = viewRange [0]
        y_range = viewRange [1]
        x_size  = abs (x_range[1] - x_range[0])
        y_size  = abs (y_range[1] - y_range[0])

        return f"x {self._format_coord(pos.x(),x_size)}&nbsp;&nbsp;y {self._format_coord(pos.y(),y_size)}"


    def _format_coord (self, coord: float, range : float) -> str:
        """ format a coordinate number depending on view range size"""
        if range < 0.01:
            dec = 5
        elif range < 0.1:
            dec = 4
        elif range < 10:
            dec = 3
        elif range < 100:
            dec = 2
        elif range < 10000:
            dec = 1
        else: 
            dec = 0
        return f"{coord:#.{dec}f}"


    def _setup_coords_item (self):
        """ setup coordinate label item"""

        self._coords_item = pg.LabelItem("", color=QColor(Artist.COLOR_LEGEND), size=f"{Artist.SIZE_SMALL}pt", justify="left")  
        self._coords_item.setParentItem(self)  
        self._coords_item.anchor(parentPos=(0,1), itemPos=(0.0,0.0), offset=(75, -20))            


    def _setup_buttons (self):
        """ setup view tool buttons"""

        # Replace PlotItem auto icon button with our own Text_Button

        p = Text_Button ("Fit", parent=self, color=QColor(Artist.COLOR_LEGEND), size=f"{Artist.SIZE_NORMAL}pt",
                        itemPos=(0,0), parentPos=(0.0,1), offset=(5,-20), frame_pad=-2)
        p.setToolTip ("Set View Range to show all data")
        p.clicked.connect (self._auto_btn_clicked)   
        self._auto_btn = p         

        # setup additional, optional button to reset view range 

        self._vb_state_changed = False 
        if self.has_reset_button:
            p = Text_Button ("Reset", parent=self, color=QColor(Artist.COLOR_LEGEND), size=f"{Artist.SIZE_NORMAL}pt",
                            itemPos=(0,0), parentPos=(0,1), offset=(30,-20), frame_pad=-2)
            p.setToolTip ("Reset to initial View Range")
            p.clicked.connect (self._reset_btn_clicked)            
            self._reset_btn = p

            QTimer().singleShot(50, self._reset_prepare)           # delayed when all initial drawing done 


    @property 
    def has_reset_button (self) -> bool:
        """ reset view button in the lower left corner"""
        # to be overridden
        return True 
    

    @override
    def updateButtons(self):
        # PlotItem override to show/hide reset button
        super().updateButtons ()
        try:
            if self.mouseHovering: 
                if self._vb_state_changed and self._reset_btn is not None:  
                    self._reset_btn.show()
                if not all(self.vb.autoRangeEnabled()) and self._auto_btn is not None:
                    self._auto_btn.show()
            else:
                if self._reset_btn is not None:  
                    self._reset_btn.hide()
                if self._auto_btn  is not None:  
                    self._auto_btn.hide()
                if self._coords_item is not None: 
                    self._coords_item.hide()
        except RuntimeError:
            pass  # this can happen if the plot has been deleted.


    def _reset_btn_clicked(self):
        """ reset button was clicked - set initial view range"""
        if self._vb_state_changed:
            self.setup_viewRange ()
            self._vb_state_changed = False


    def _auto_btn_clicked(self):
        """ auto button was clicked - set view range to show all data"""
        self.viewBox.enableAutoRange()
        self._auto_btn.hide()
        self._vb_state_changed = False


    def _reset_prepare (self):
        """ prepare reset button - save initial range"""
        self.sigRangeChanged.connect(self._viewRangeChanged)


    def _viewRangeChanged (self): 
        """ slot - view Range changed"""
        self._vb_state_changed = True 
    

    def _handle_broken_xLink (self):
        """ handle broken xlink of self - if my viewbox is xlinked from another item which is invisible"""

        # sanity check - if no xlink - nothing to do
        linked_vb : pg.ViewBox = self.viewBox.linkedView(0)    
        if not linked_vb or linked_vb.isVisible(): return

        # unlink 

        logger.debug (f"{self} unlink from invisible viewbox" )
        self.viewBox.setXLink (None)

        self._vb_state_changed = True 
        self._viewRange_set = False
        self.refresh()


    @property
    def viewBox (self) -> pg.ViewBox:
        """ viewBox of self""" 
        return self.getViewBox()

    def data_object (self): 
        # to be ooverloaded - or implemented with semantic name 
        if callable(self._data_object):
            return self._data_object()
        else: 
            return self._data_object


    def data_list (self): 
        # to be overloaded - or implemented with semantic name        
        if isinstance (self.data_object(), list):
            return self.data_object()
        else: 
            return [self.data_object()]   


    def isVisible_effective (self) -> bool:
        """ internal visibility check including parent diagram"""

        # check if parent diagram is visible 
        if self._parent is not None:
            if not self._parent.isVisible():
                return False
        return super().isVisible()


    def refresh(self): 
        """ refresh my artists and section panel """

        refresh_done = False

        # check if parent widget is visible 
        if not self.isVisible_effective():
            return

        if self._section_panel is not None: 
            # refresh artists only if self section is switched on 
            if self.section_panel.switched_on:
                self.refresh_artists()          # first artist and then panel 
                refresh_done = True

            self.section_panel.refresh()

        else: 
            self.refresh_artists() 
            refresh_done = True

        # initial setup of viewRange if artists were shown by refresh

        if not self._viewRange_set and refresh_done:
            self.setup_viewRange()   
            self._viewRange_set = True

        # plot title and sub title with default values of class

        self.plot_title () 


    def setup_artists (self):
        """ create and setup the artists of self"""
        # must be implemented by subclass
        
        logger.warning (f"{self} no artists are setup")


    def setup_viewRange (self):
        """ define view range of this plotItem"""
        # must be implemented by subclass

        logger.warning (f"{self} no view range defined")


    def setup_axis (self):
        """ setup axis of of this plotItem"""
        # can be implemented by subclass
        
        # define a constant width 
        yaxis : pg.AxisItem = self.getAxis ('left')
        yaxis.setWidth (40)


    def refresh_artists (self):
        """ refresh all artists of self - can be overridden"""
   
        # refresh only if self is shown
        if not self.show:
            return
        
        logger.debug (f"{self} refresh artists")
        
        for artist in self._artists:
            artist.refresh()


    def plot_title (self, 
                    title : str|None = None,
                    title_size : int = None,
                    title_color : str|QColor = None,
                    subtitle : str|None = None, 
                    align :str ='left', 
                    offset : tuple = (50,5)):
        """plot a title, optionally with a sub title, at fixed position

        Args:
            title: optional - default is class.title
            title_size: optional - title font size in pt 
            title_color: optional - title color as String or QColor
            subtitle: optional - default is class.subtitle
            align: aligned to the left or right of th item .
            offset: from the upper left (right) corner in pixel  
        """

        if title is None:
            if self.title == "name":
                title = self.name
            elif self.title is not None:
                title = self.title
            else: 
                return

        if title_size is None:
            title_size = Artist.SIZE_HEADER  

        if subtitle is None:
            subtitle = self.subtitle

        # remove existing title item 
        if isinstance (self._title_item, pg.LabelItem):
            if self._title_item:
                self.scene().removeItem (self._title_item)      # was added directly to the scene via setParentItem
            if self._subtitle_item:
                self.scene().removeItem (self._subtitle_item)    
       

        if align == 'left':
            parentPos = (0.0)                               # parent x starts at PlotItem (including axis)       
            itemPos   = (0,0)
        else:  
            parentPos = (0.98,0)
            itemPos   = (1,0)

        if title_color is None: 
            color = Artist.COLOR_HEADER
        else:
            color = title_color

        p1 = pg.LabelItem(title, color=color, size=f"{title_size}pt")    

        p1.setParentItem(self)                            # add to self (Diagram Item) for absolute position 
        p1.anchor(itemPos=itemPos, parentPos=parentPos, offset=offset)
        p1.setZValue(5)
        self._title_item = p1

        if subtitle is not None:
            sub_offset = (offset[0], offset[1]+30)
            p2 = pg.LabelItem(subtitle, color=QColor(Artist.COLOR_LEGEND), size=f"{Artist.SIZE_NORMAL}pt")    
            p2.setParentItem(self)                            # add to self (Diagram Item) for absolute position 
            p2.anchor(itemPos=itemPos, parentPos=parentPos, offset=sub_offset)
            p2.setZValue(5)
            self._subtitle_item = p2 


    @property
    def section_panel (self) -> Edit_Panel | None:
        """ small section panel representing self in view panel"""
        # overload for constructor 
        return  self._section_panel
